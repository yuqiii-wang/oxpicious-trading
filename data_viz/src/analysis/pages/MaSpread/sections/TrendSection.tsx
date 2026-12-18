/**
 * TrendSection — the signals tier's trend phase chips (top / bottom /
 * rise / fall, multi-pick; analysis.trend_days via the trend-spans API —
 * the RSI re-entry classification shared with the rule cells, replacing
 * the retired client-side close-vs-MA60 classifier 2026-10-15): rise/
 * fall = the RSI(10) momentum episodes + the 2026-10-21 travel claim
 * (a traveling MA252-gap extreme claims rise/fall directly),
 * top/bottom = the STATIONED MA252-gap extremes. Each picked phase
 * shades its own date spans (light red / green / blue / amber) on
 * every selected pair (date-based rects). A pick takes the panel's
 * single shade slot — the other shade rows' picks clear (that handler
 * lives in the panel).
 *
 * The SECOND row filters which spans shade, by continuation-period rank
 * (the API's rank_pct — cume_dist over span_days within the code's own
 * same-phase spans of the window; ties ride together): 100% all (the
 * default), 20% top (the longest continuation periods — the extreme
 * spells), 80% regular (the rest). The row appears only once a phase
 * chip is picked; when the code's spans are unavailable (still loading
 * or none) the row shows its buttons DISABLED (2026-12-16,
 * user-directed "the 2nd row only shows up on clicked 1st row any btn;
 * if data is not available, should show disabled btns; onclicked other
 * btn should auto untick the btn" — the single-select the scalar state
 * already gives).
 */
import { Box, Chip, Typography } from "@mui/material";
import {
  TREND_TYPES,
  TREND_TYPE_LABELS,
  TREND_ACCENTS,
  TREND_SPAN_FILTERS,
  type TrendType,
  type TrendSpanFilter,
} from "../chartOption";
import { SectionLabel } from "../SectionLabel";
import { PERIOD_GRID_SX, PERIOD_CHIP_SX } from "../constants";

interface Props {
  trendPicks: Set<TrendType>;
  onToggle: (t: TrendType) => void;
  /** The 2nd row's span filter (default "all"). */
  spanFilter: TrendSpanFilter;
  onSpanFilter: (f: TrendSpanFilter) => void;
  /** The code's trend spans have landed (the 2nd row's data). */
  spansReady: boolean;
}

export function TrendSection({
  trendPicks,
  onToggle,
  spanFilter,
  onSpanFilter,
  spansReady,
}: Props) {
  return (
    <>
      <Box sx={{ ...PERIOD_GRID_SX, mt: 1 }}>
        <SectionLabel id="trendBands" active={trendPicks.size > 0} />
        {TREND_TYPES.map((t, col) => (
          <Chip
            key={t}
            label={TREND_TYPE_LABELS[t]}
            size="small"
            clickable
            color={trendPicks.has(t) ? "primary" : "default"}
            variant={trendPicks.has(t) ? "filled" : "outlined"}
            onClick={() => onToggle(t)}
            sx={{
              gridColumn: col + 1,
              ...PERIOD_CHIP_SX,
              ...(trendPicks.has(t)
                ? {
                    color: TREND_ACCENTS[t],
                    borderColor: TREND_ACCENTS[t],
                  }
                : {}),
            }}
          />
        ))}
        {/* 2nd row — the span filter by continuation-period rank
            (rank_pct): shows only once a phase chip is picked; the
            buttons sit DISABLED until the code's spans have landed
            (loading / none); single-select (the scalar filter state
            auto-unticks the others), default "all", aligned under the
            phase chips (the buttons are self-describing; the semantics
            ride the caption). */}
        {trendPicks.size > 0 &&
          TREND_SPAN_FILTERS.map((f, col) => (
            <Chip
              key={f.key}
              label={f.label}
              size="small"
              disabled={!spansReady}
              color={spanFilter === f.key ? "primary" : "default"}
              variant={spanFilter === f.key ? "filled" : "outlined"}
              onClick={() => onSpanFilter(f.key)}
              sx={{ gridColumn: col + 1, ...PERIOD_CHIP_SX }}
            />
          ))}
      </Box>
      {trendPicks.size > 0 && (
        <Typography
          variant="caption"
          color="text.secondary"
          sx={{ display: "block", mt: 0.5, fontSize: "0.65rem" }}
        >
          signals-tier trend spans shaded (analysis.trend_days) — rise /
          fall: RSI(10) re-entry momentum episodes + the travel claim
          (a MA252-gap extreme whose leg traveled ≥4 average daily
          moves from the prior 60-row high/low with the guard agreeing
          claims rise/fall directly) · top / bottom: the STATIONED
          MA252-gap extremes (RSI re-cross of 50 after a deep ≤30/≥70
          anchor flips the trend within 40d) · unknown = background ·
          dates from the rules tier, drawn on every pair
          {!spansReady && " · spans loading / unavailable — the filter row is disabled"}
          {spansReady && spanFilter !== "all" && (
            <>
              {" · "}
              {spanFilter === "top"
                ? "20% top — the longest continuation periods only"
                : "80% regular — the shorter continuation periods only"}
              {" (ranked by span length within the code's own spans of the same phase; ties ride together)"}
            </>
          )}
        </Typography>
      )}
    </>
  );
}
