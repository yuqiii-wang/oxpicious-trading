/**
 * ValuationCurvesChart — the picked security's VALUATION CURVES of one
 * valuation type: one line per rule under the type (every rule has a
 * valuation curve; several rules = several curves). Presentational: the
 * PARENT owns the curves response (never let the chart fetch its own —
 * the signal-code-trend kit's rule) and passes the ad-hoc run control
 * (the freshness line + AnalysisRunButton) through `children`, rendered
 * in every state by the base chart.
 *
 * THE READ MODE rides the SHARED OhlcModeToggle (Absolute | % Change —
 * the ma-spread / hot-tech read toggle, used verbatim) and DEFAULTS TO
 * THE % READ (user-directed 2026-12-06 "in plot use abs/pct (use the
 * shared component), default to pct"): the % read plots the curve's
 * own-history trailing percentile — where the valuation sits against
 * its own history, with the rule's two side zones drawn. The default is
 * DERIVED, never forced — now PER YEAR PAGE (2026-12-07): a page whose
 * year holds no percentile (the warm-up head — the rank needs its full
 * trailing window, so a 2020-start curve's first year has none) opens on
 * the absolute read instead of a blank plot; the user's own pick then
 * holds, even where the picked read shows nothing.
 *
 * THE YEAR PAGINATION (user-directed 2026-12-07 "add pagination that one
 * page show one year's all months"): ◀ earlier year / a year Select
 * (aria-label "Curve year", the newest suffixed "· latest", an "All
 * years" option) / ▶ later year — ONE PAGE SHOWS ONE YEAR, all its
 * months, by narrowing the chart's dataZoom window to that year (the
 * slider keeps the whole history with the page's slice lifted out). The
 * default page is the NEWEST year; a pick the current curve doesn't
 * carry (another security / type) falls back to it — the panel's
 * derived-pick pattern.
 */
import { useMemo, useState, type ReactNode } from "react";
import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import {
  Box,
  IconButton,
  MenuItem,
  Select,
} from "@mui/material";
import {
  BaseChart,
  useChartThemeMode,
} from "@/shared/charts/base-chart";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import OhlcModeToggle from "@/shared/components/OhlcModeToggle";
import type { OhlcMode } from "@/lib/ohlc";
import type { ValuationCurve } from "@shared/types";
import {
  buildValuationCurvesOption,
  curveReadValue,
  type CurveYearPage,
  type SideZones,
} from "./valuationCurvesOption";
import {
  formatCurveValue,
  valuationTypeLabel,
} from "./valuationMeta";

/** Identity-stable empty default — a fresh [] per render would dirty the
 *  option memo and force a full notMerge chart rebuild (ui-charts). */
const NO_CURVES: ValuationCurve[] = [];

interface Props extends BaseChartProps {
  /** The security's display name (the chart title). */
  name: string;
  valuationType: string;
  /** The type's curves — one per rule, each oldest first. */
  curves?: ValuationCurve[];
  /** The rule's two side zones of the % read (the picked type's rule
   *  document: evaluation.zone_frac + reading.cheap_end). */
  zones?: SideZones | null;
  /** The in-card controls: the freshness line + the ad-hoc run button. */
  children?: ReactNode;
}

export default function ValuationCurvesChart(
  { name, valuationType, curves = NO_CURVES, zones = null, children, ...base }: Props,
) {
  const themeMode = useChartThemeMode();
  // null = the user has not picked a read yet — the derived default rules
  const [picked, setPicked] = useState<OhlcMode | null>(null);
  const hasAbs = curves.some((cv) => cv.points.some((p) => p.value != null));
  const hasPct = curves.some((cv) => cv.points.some((p) => p.pct_rank != null));
  const hasRows = hasAbs || hasPct;

  // -- the YEAR PAGINATION ------------------------------------------------
  // the shared category axis = the first non-empty curve's dates
  const dates = useMemo(
    () => curves.find((cv) => cv.points.length > 0)?.points.map((p) => p.date) ?? [],
    [curves],
  );
  const years = useMemo(
    () => Array.from(new Set(dates.map((d) => d.slice(0, 4)))).sort(),
    [dates],
  );
  // the YEAR pick — null = derived (the newest year: pagination is the
  // default view); a pick the current curve doesn't carry falls back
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
  // the RESOLVED year's index in the pager's years (the ◀ ▶ steps walk it)
  const yearIdx = year === "all" ? -1 : years.indexOf(String(year));
  // the page's dataZoom window: the year's first .. last point, as
  // percents of the shared axis ("all years" = the whole history)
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

  // the derived read default, PER PAGE: a year without a percentile yet
  // (the rank warm-up head) opens on the absolute read, not a blank plot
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
        ? buildValuationCurvesOption(curves, mode, themeMode, zones, page)
        : null,
    [plotted, curves, mode, themeMode, zones, page],
  );

  const subtitle = hasRows
    ? [
        `${curves.length} rule${curves.length === 1 ? "" : "s"} · ${curves.length} curve${curves.length === 1 ? "" : "s"}`,
        ...curves.map((cv) => {
          // the newest point that carries the picked read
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
    ? `No valuation rows for this security + ${valuationTypeLabel(valuationType)} yet`
    : !hasPct || year === "all"
      ? "No percentile rank yet — the valuation's own-history window is still warming up (Absolute shows the level)"
      : `No percentile rank in ${year} yet — the rank's own-history window was still warming up that year (Absolute shows the level)`;

  return (
    <BaseChart
      variant="card"
      title={`${name} — ${valuationTypeLabel(valuationType)} valuation curves`}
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
        <OhlcModeToggle value={mode} onChange={setPicked} />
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
