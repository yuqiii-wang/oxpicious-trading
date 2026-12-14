/**
 * RisksCurvesChart — the picked security's RISK CURVES of one risk type:
 * one line per rule under the type. Mirrors
 * Signals/Valuation/ValuationCurvesChart.tsx:
 *   • shared OhlcModeToggle (Absolute | % Change) defaulting to % per
 *     year page (falls back to Absolute on warm-up years with no rank);
 *   • year pagination (◀ / Select "Curve year" / ▶, newest year default);
 *   • freshness caption + AnalysisRunButton passed through `children`.
 */
import { useMemo, useState, type ReactNode } from "react";
import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import { Box, IconButton, MenuItem, Select } from "@mui/material";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import OhlcModeToggle from "@/shared/components/OhlcModeToggle";
import type { OhlcMode } from "@/lib/ohlc";
import type { RiskCurve } from "@shared/types";
import {
  buildRisksCurvesOption,
  curveReadValue,
  type CurveYearPage,
  type RiskSideZones,
} from "./risksCurvesOption";
import { formatCurveValue, riskTypeLabel } from "./risksMeta";

const NO_CURVES: RiskCurve[] = [];

interface Props extends BaseChartProps {
  name: string;
  riskType: string;
  curves?: RiskCurve[];
  zones?: RiskSideZones | null;
  children?: ReactNode;
}

export default function RisksCurvesChart(
  { name, riskType, curves = NO_CURVES, zones = null, children, ...base }: Props,
) {
  const themeMode = useChartThemeMode();
  const [picked, setPicked] = useState<OhlcMode | null>(null);
  const hasAbs = curves.some((cv) => cv.points.some((p) => p.value != null));
  const hasPct = curves.some((cv) => cv.points.some((p) => p.pct_rank != null));
  const hasRows = hasAbs || hasPct;

  const dates = useMemo(
    () => curves.find((cv) => cv.points.length > 0)?.points.map((p) => p.date) ?? [],
    [curves],
  );
  const years = useMemo(
    () => Array.from(new Set(dates.map((d) => d.slice(0, 4)))).sort(),
    [dates],
  );
  const [pickedYear, setPickedYear] = useState<number | "all" | null>(null);
  const year: number | "all" =
    pickedYear === "all"
      ? "all"
      : typeof pickedYear === "number" &&
          years.indexOf(String(pickedYear)) >= 0
        ? pickedYear
        : years.length > 0
          ? Number(years[years.length - 1])
          : "all";
  const yearIdx = year === "all" ? -1 : years.indexOf(String(year));
  const page = useMemo<CurveYearPage | null>(() => {
    if (year === "all" || dates.length < 2) return null;
    const prefix = String(year);
    const start = dates.findIndex((d) => d.startsWith(prefix));
    if (start < 0) return null;
    let end = start;
    for (let i = dates.length - 1; i > start; i--) {
      if (dates[i].startsWith(prefix)) {
        end = i;
        break;
      }
    }
    const span = dates.length - 1;
    return { startPct: (start / span) * 100, endPct: (end / span) * 100 };
  }, [year, dates]);

  const pageHasPct = useMemo(() => {
    if (year === "all") return hasPct;
    const prefix = String(year);
    return curves.some((cv) =>
      cv.points.some((p) => p.date.startsWith(prefix) && p.pct_rank != null));
  }, [curves, year, hasPct]);
  const mode: OhlcMode = picked ?? (pageHasPct ? "percentage" : "absolute");
  const plotted = mode === "percentage" ? hasPct : hasAbs;

  const option = useMemo(
    () =>
      plotted
        ? buildRisksCurvesOption(curves, mode, themeMode, zones, page)
        : null,
    [plotted, curves, mode, themeMode, zones, page],
  );

  const subtitle = hasRows
    ? [
        `${curves.length} rule${curves.length === 1 ? "" : "s"} · ${curves.length} curve${curves.length === 1 ? "" : "s"}`,
        ...curves.map((cv) => {
          const last = [...cv.points].reverse().find(
            (p) => curveReadValue(p, mode) != null,
          );
          return last
            ? `${cv.label} ${formatCurveValue(
                mode === "percentage" ? "percentile" : cv.unit,
                curveReadValue(last, mode) as number,
              )} (${last.date})`
            : `${cv.label} —`;
        }),
      ].join(" · ")
    : undefined;

  const emptyText = !hasRows
    ? `No risk rows for this security + ${riskTypeLabel(riskType)} yet`
    : !hasPct || year === "all"
      ? "No percentile rank yet — the risk curve's own-history window is still warming up (Absolute shows the level)"
      : `No percentile rank in ${year} yet — the rank's own-history window was still warming up that year (Absolute shows the level)`;

  return (
    <BaseChart
      variant="card"
      title={`${name} — ${riskTypeLabel(riskType)} risk curves`}
      subtitle={subtitle}
      option={option}
      emptyText={emptyText}
      height={380}
      {...base}
    >
      <Box
        sx={{
          display: "flex",
          alignItems: "center",
          gap: 1,
          px: 0.5,
          pb: 0.5,
          flexWrap: "wrap",
        }}
      >
        {/* the shared Absolute | % toggle only when a rank exists — a
            curve that ships no pct_rank would dead-end on the % read */}
        {hasPct && (
          <OhlcModeToggle value={mode} onChange={setPicked} />
        )}
        {years.length > 0 && (
          <Box sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}>
            <IconButton
              size="small"
              title="Earlier year"
              aria-label="Earlier year"
              disabled={yearIdx <= 0}
              onClick={() => setPickedYear(Number(years[yearIdx - 1]))}
            >
              <ChevronLeft fontSize="inherit" />
            </IconButton>
            <Select
              size="small"
              value={year === "all" ? "all" : String(year)}
              onChange={(e) =>
                setPickedYear(
                  e.target.value === "all" ? "all" : Number(e.target.value),
                )}
              sx={{ fontSize: "0.75rem", "& .MuiSelect-select": { py: 0.25 } }}
              inputProps={{ "aria-label": "Curve year" }}
            >
              {[...years].reverse().map((y) => (
                <MenuItem key={y} value={y} dense>
                  {y}
                  {y === years[years.length - 1] ? " · latest" : ""}
                </MenuItem>
              ))}
              <MenuItem value="all" dense>All years</MenuItem>
            </Select>
            <IconButton
              size="small"
              title="Later year"
              aria-label="Later year"
              disabled={yearIdx < 0 || yearIdx >= years.length - 1}
              onClick={() => setPickedYear(Number(years[yearIdx + 1]))}
            >
              <ChevronRight fontSize="inherit" />
            </IconButton>
          </Box>
        )}
        <Box
          sx={{
            ml: "auto",
            display: "flex",
            alignItems: "center",
            gap: 1,
            flexWrap: "wrap",
          }}
        >
          {children}
        </Box>
      </Box>
    </BaseChart>
  );
}
