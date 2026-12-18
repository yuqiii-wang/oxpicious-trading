/**
 * useYearPage — the YEAR PAGE state of a date-axis chart (the signals
 * pages' curve / state-timeline charts): the NEWEST year is the default
 * page; the user's own pick holds while the axis carries it. The ◀ / Select
 * / ▶ controls are the sibling YearPager component; the page's window is
 * fed to the chart option's dataZoom. Extracted 2026-12-14 from the Risks /
 * Valuation curves charts' identical private copies (the Signals Metadata
 * chart is the third user) — those two fold onto it when next touched.
 */
import { useMemo, useState } from "react";

/** One year's window on a date axis, as axis percentages (the dataZoom
 *  start / end of the year's first .. last row). */
export interface YearWindow {
  startPct: number;
  endPct: number;
}

/** The calendar years a date axis carries ("YYYY-MM-DD" strings),
 *  ascending. */
export function axisYears(dates: readonly string[]): number[] {
  return Array.from(new Set(dates.map((d) => d.slice(0, 4))))
    .sort()
    .map(Number);
}

/** One year's page on a date axis, oldest-first: the percent span from the
 *  year's first to its last row. Null for "all years" or an axis shorter
 *  than two rows (nothing to page). */
export function yearWindow(
  dates: readonly string[],
  year: number | "all",
): YearWindow | null {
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
}

export interface YearPage {
  /** Every year the axis carries, ascending. */
  years: number[];
  /** The year IN FORCE — the RESOLVED one, never the raw pick (the
   *  derived default pick is null). */
  year: number | "all";
  /** The resolved year's index into `years` (-1 for "all"). */
  yearIdx: number;
  /** The in-force year's dataZoom window (null = the whole axis). */
  window: YearWindow | null;
  /** The user's pick (null = none made — the derived default rules). */
  pickedYear: number | "all" | null;
  setPickedYear: (year: number | "all" | null) => void;
}

/**
 * The year page state of one date axis: the NEWEST year is the default
 * page (pagination is the landing view); the user's own pick holds while
 * the axis carries that year, and falls back to the default otherwise
 * (another security / series — the derived-pick pattern).
 */
export function useYearPage(dates: readonly string[]): YearPage {
  const years = useMemo(() => axisYears(dates), [dates]);
  const [pickedYear, setPickedYear] = useState<number | "all" | null>(null);
  const year: number | "all" =
    pickedYear === "all"
      ? "all"
      : typeof pickedYear === "number" && years.indexOf(pickedYear) >= 0
        ? pickedYear
        : years.length > 0
          ? years[years.length - 1]
          : "all";
  const yearIdx = year === "all" ? -1 : years.indexOf(year);
  const window = useMemo(() => yearWindow(dates, year), [dates, year]);
  return { years, year, yearIdx, window, pickedYear, setPickedYear };
}
