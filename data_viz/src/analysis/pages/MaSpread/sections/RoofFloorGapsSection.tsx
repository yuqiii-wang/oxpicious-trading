/**
 * RoofFloorGapsSection — the "Roof/Floor Gaps" row BELOW the Roof/Floor
 * Trendlines row: the same six window buttons (60d … 5y) on the period
 * grid, but the chart switches to the GAPS rendering — the envelope +
 * the rise/fall slope lines ONLY (the (top, 2nd)-anchor roof/floor
 * trendlines and their markers are the Trendlines row's; this row draws
 * just the 1st-extreme→clicked-close slope lines), while the right axis
 * carries the gap plot — the close's gap since the day range's low/high
 * (roofFloor/gapLines.ts). The rebound audit (the Trendlines row's
 * funnel) does not run here. Clicking a window is EXCLUSIVE with the
 * Trendlines row's pick (they share the one enabled window + mode slot —
 * the handler lives in the panel).
 */
import { Box, Chip, Typography } from "@mui/material";
import { SectionLabel } from "../SectionLabel";
import { ROOF_FLOOR_WINDOWS, PERIOD_GRID_SX, PERIOD_CHIP_SX, roofFloorWindowLabel } from "../constants";

interface Props {
  /** The enabled roof/floor window (shared with the Trendlines row) —
   *  the Gaps row shows a picked chip only when it owns the mode. */
  roofFloorWindow: number | null;
  roofFloorMode: "trend" | "gaps";
  onWindowClick: (w: number) => void;
  disabled: boolean;
  anchorIdx: number | null;
  /** The pair rows' closes — the anchor captions' date source. */
  firstPairRows: Array<{ date: string }>;
}

export function RoofFloorGapsSection(props: Props) {
  const { roofFloorWindow, roofFloorMode, onWindowClick, disabled, anchorIdx, firstPairRows } = props;
  const active = roofFloorWindow != null && roofFloorMode === "gaps";
  return (
    <>
      {/* Same grid alignment as the Trendlines row: label spans the full
          width, buttons at columns 3-8 (60d under the MA60 column). */}
      <Box sx={{ ...PERIOD_GRID_SX, mt: 1 }}>
        <SectionLabel id="roofFloorGaps" active={active} />
        {ROOF_FLOOR_WINDOWS.map((w, col) => (
          <Chip
            key={w}
            label={roofFloorWindowLabel(w)}
            size="small"
            clickable
            disabled={disabled}
            color={active && roofFloorWindow === w ? "primary" : "default"}
            variant={active && roofFloorWindow === w ? "filled" : "outlined"}
            onClick={() => onWindowClick(w)}
            sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
          />
        ))}
      </Box>
      {active && roofFloorWindow != null && (
        <Typography
          variant="caption"
          color="text.secondary"
          sx={{ display: "block", mt: 0.5, fontSize: "0.65rem" }}
        >
          main: solid Rise/Fall slope lines from the window's lowest/highest
          close (a solid triangle marks the 1st extreme) to the clicked
          date's close (click a date) · gap plot: right axis gap
          since the day range's low/high (close − the range's lowest/highest
          close)
          {anchorIdx != null && firstPairRows[anchorIdx]
            ? ` · anchor ${firstPairRows[anchorIdx].date}`
            : ""}
          {" "}· source: analysis.mov_ave_spreads_roof_and_floor_lines
        </Typography>
      )}
    </>
  );
}
