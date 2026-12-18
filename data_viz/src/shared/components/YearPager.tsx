/**
 * YearPager — the YEAR PAGINATION of a date-axis chart (the signals
 * pages' curve / state-timeline charts): ◀ "Earlier year" / a year Select
 * (every year the axis carries, the newest suffixed "· latest", plus an
 * "All years" option) / ▶ "Later year". One page shows one year's rows by
 * narrowing the chart's dataZoom window to that year's first .. last
 * point (the slider keeps the whole history with the page's slice lifted
 * out; dragging stays free and the option rebuild snaps back to the page).
 *
 * Extracted 2026-12-14 from the Risks / Valuation curves charts' identical
 * private copies (the Signals Metadata chart is the third user) — those two
 * fold onto this component when next touched.
 */
import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import { Box, IconButton, MenuItem, Select } from "@mui/material";

interface Props {
  /** Every year the axis carries, ascending. */
  years: readonly number[];
  /** The year in force (a member of `years`, or "all"). */
  year: number | "all";
  /** The in-force year's index into `years` (-1 for "all") — drives the
   *  arrows' disables. */
  yearIdx: number;
  onChange: (year: number | "all") => void;
  /** The Select's accessible name. */
  label?: string;
}

/** The ◀ / Select / ▶ controls. Renders nothing on an axis with no year
 *  (nothing to page). */
export default function YearPager({
  years,
  year,
  yearIdx,
  onChange,
  label = "Chart year",
}: Props) {
  if (years.length === 0) return null;
  return (
    <Box sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}>
      <IconButton
        size="small"
        title="Earlier year"
        aria-label="Earlier year"
        disabled={yearIdx <= 0}
        onClick={() => onChange(years[yearIdx - 1])}
      >
        <ChevronLeft fontSize="inherit" />
      </IconButton>
      <Select
        size="small"
        value={year === "all" ? "all" : String(year)}
        onChange={(e) =>
          onChange(e.target.value === "all" ? "all" : Number(e.target.value))
        }
        sx={{ fontSize: "0.75rem", "& .MuiSelect-select": { py: 0.25 } }}
        inputProps={{ "aria-label": label }}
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
        onClick={() => onChange(years[yearIdx + 1])}
      >
        <ChevronRight fontSize="inherit" />
      </IconButton>
    </Box>
  );
}
