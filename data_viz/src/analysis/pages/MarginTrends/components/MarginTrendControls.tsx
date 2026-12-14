/**
 * MarginTrendControls — the display-control row of the Margin Trends chart:
 * the Balance | Buy series toggle, the (industry attribution) Raw |
 * Normalized value-mode toggle, the security multi-select Autocomplete
 * (highlight selector), and — normalized industry mode — the MA-SPREAD
 * style overlay button group: the Roof/Floor Trendlines + Roof/Floor Gaps
 * rows (the ma-spread section model — the same six window chips, one
 * shared window+mode slot, exclusive) and the EMA6 button (the third
 * overlay of the same exclusive group). Data-selection filters
 * (attribution scope, exchange, broad-market proxy underlying,
 * classification trees) live in the nav above.
 */
import {
  Autocomplete,
  Box,
  Chip,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import type { MarginSecurity } from "@shared/types";
import { SectionLabel } from "@/shared/components/section-label/SectionLabel";
import { GAP_WINDOWS, gapWindowLabel } from "../constants";
import type {
  MarginCategory,
  MarginSeries,
  MarginValueMode,
  RfMode,
} from "../constants";

export interface MarginTrendControlsProps {
  series: MarginSeries;
  onSeriesChange: (s: MarginSeries) => void;
  seriesOptions: MarginSeries[];
  /** Raw | Normalized value-mode toggle (industry attribution only — the
   *  only one backed by analysis.margin_industry_stats); renders when
   *  both props are given. */
  valueMode?: MarginValueMode;
  onValueModeChange?: (m: MarginValueMode) => void;
  /** Margin category toggle (industry attribution only, 2026-12-12):
   *  which member side the curve plots — All (combined SUM(stock+etf))
   *  | ETF | Stock (member-index compositions). Renders when both props
   *  are given. */
  category?: MarginCategory;
  onCategoryChange?: (c: MarginCategory) => void;
  /** The Roof/Floor + EMA6 overlay group (normalized industry mode only —
   *  rendered when onRfWindowClick is given): the MA-SPREAD section
   *  style. The Trendlines and Gaps rows share the one window+mode slot
   *  (clicking a chip in one row claims it exclusively); the EMA6 button
   *  is the third overlay. Clicking the ACTIVE chip turns that overlay
   *  off. rfWindow null = the Roof/Floor overlay is off. */
  rfWindow?: number | null;
  rfMode?: RfMode;
  onRfWindowClick?: (w: number, mode: RfMode) => void;
  ema6On?: boolean;
  onEma6Toggle?: () => void;
  securities: MarginSecurity[];
  selectedSecurities: MarginSecurity[];
  onSelectedChange: (secs: MarginSecurity[]) => void;
  /** Hide the Autocomplete (single-item mode shows exactly one security). */
  showAutocomplete: boolean;
}

export function MarginTrendControls({
  series,
  onSeriesChange,
  seriesOptions,
  valueMode,
  onValueModeChange,
  category,
  onCategoryChange,
  rfWindow,
  rfMode,
  onRfWindowClick,
  ema6On,
  onEma6Toggle,
  securities,
  selectedSecurities,
  onSelectedChange,
  showAutocomplete,
}: MarginTrendControlsProps) {
  const selectedCodes = selectedSecurities.map((s) => s.code);
  const showValueMode =
    valueMode != null && onValueModeChange != null;
  const showCategory = category != null && onCategoryChange != null;
  const showHighlight = showAutocomplete && securities.length > 0;
  const showOverlayGroup = onRfWindowClick != null;
  const trendActive = !!showOverlayGroup && rfMode === "trend" && rfWindow != null;
  const gapsActive = !!showOverlayGroup && rfMode === "gaps" && rfWindow != null;
  // One overlay-row body shared by the Trendlines and Gaps rows (the
  // ma-spread section pattern: label + the same six window chips; the
  // rows differ only in the doc label and which mode a click claims).
  const rfRow = (mode: RfMode, docId: string, active: boolean) => (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
      <Box sx={{ width: 152, flex: "none" }}>
        <SectionLabel docId={docId} active={active} />
      </Box>
      {GAP_WINDOWS.map((w) => {
        const picked = active && rfWindow === w;
        return (
          <Chip
            key={w}
            label={gapWindowLabel(w)}
            size="small"
            clickable
            color={picked ? "primary" : "default"}
            variant={picked ? "filled" : "outlined"}
            title={
              mode === "trend"
                ? `Roof(${w}d)/Floor(${w}d) — the trailing ${w}-row rolling max/min LINES of the normalized curve (member-change dates excluded)`
                : `Gap Low/High(${w}d) — curve − trailing ${w}-row rolling min/max of the normalized curve (member-change dates excluded)`
            }
            onClick={() => onRfWindowClick!(w, mode)}
          />
        );
      })}
    </Box>
  );
  return (
    <Box
      sx={{
        display: "flex",
        justifyContent: "space-between",
        alignItems: "flex-start",
        gap: 2,
        flexWrap: "wrap",
        mb: 1,
      }}
    >
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
        <ToggleButtonGroup
          value={series}
          exclusive
          size="small"
          onChange={(_, v: MarginSeries | null) => v && onSeriesChange(v)}
        >
          {seriesOptions.map((s) => (
            <ToggleButton key={s} value={s}>
              {s === "balance" ? "Balance" : "Buy"}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
        {showValueMode && (
          <ToggleButtonGroup
            value={valueMode}
            exclusive
            size="small"
            onChange={(_, v: MarginValueMode | null) => v && onValueModeChange!(v)}
          >
            <ToggleButton value="raw" title="member-total curve: SUM(stock+etf)">
              Raw
            </ToggleButton>
            <ToggleButton
              value="normalized"
              title="per-member average: SUM of the per-side AVG over non-null non-zero members"
            >
              Normalized
            </ToggleButton>
          </ToggleButtonGroup>
        )}
        {showCategory && (
          <ToggleButtonGroup
            value={category}
            exclusive
            size="small"
            onChange={(_, v: MarginCategory | null) => v && onCategoryChange!(v)}
          >
            <ToggleButton value="all" title="combined member-total curve: SUM(stock+etf)">
              All
            </ToggleButton>
            <ToggleButton
              value="etf"
              title="ETF members only — the ETF-side margin (ETFs mapped via their tracked index's industry)"
            >
              ETF
            </ToggleButton>
            <ToggleButton
              value="stock"
              title="Stock members only — the composition-union stock margin (member indices' stock compositions)"
            >
              Stock
            </ToggleButton>
          </ToggleButtonGroup>
        )}
      </Box>

      {showOverlayGroup && (
        // The MA-SPREAD style overlay group — a full-width wrapped row of
        // three labeled sections (Trendlines | Gaps share the window slot;
        // EMA6 is a single button), exclusive like the ma-spread sections.
        <Box
          sx={{
            display: "flex",
            flexDirection: "column",
            gap: 0.25,
            flexBasis: "100%",
          }}
        >
          {rfRow("trend", "ui.margin.trends.group.roofFloorTrend", trendActive)}
          {rfRow("gaps", "ui.margin.trends.group.roofFloorGaps", gapsActive)}
          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            <Box sx={{ width: 152, flex: "none" }}>
              <SectionLabel
                docId="ui.margin.trends.group.ema6"
                active={!!ema6On}
              />
            </Box>
            <Chip
              label="EMA6"
              size="small"
              clickable={series === "balance"}
              disabled={series !== "balance"}
              color={ema6On ? "primary" : "default"}
              variant={ema6On ? "filled" : "outlined"}
              title={
                series === "balance"
                  ? "EMA6 — the balance curve's 6-day EMA on the same y-axis (member-change dates skipped)"
                  : "EMA6 applies to the Balance series only — switch back to Balance to toggle it"
              }
              onClick={() => onEma6Toggle!()}
            />
          </Box>
        </Box>
      )}

      {showHighlight && (
        <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexGrow: 1, maxWidth: 560 }}>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            Highlight:
          </Typography>
          <Autocomplete
            multiple
            size="small"
            sx={{ minWidth: 280, flexGrow: 1 }}
            options={securities}
            value={selectedSecurities}
            getOptionLabel={(opt) => `${opt.label} (${opt.code})`}
            isOptionEqualToValue={(opt, val) => opt.code === val.code}
            onChange={(_, val) => onSelectedChange(val)}
            renderTags={(value, getTagProps) =>
              value.map((opt, idx) => {
                const { key: tagKey, ...tagProps } = getTagProps({ index: idx });
                return (
                  <Chip
                    key={tagKey}
                    {...tagProps}
                    label={opt.label || opt.code}
                    size="small"
                    color={value.length >= 2 ? "primary" : "default"}
                  />
                );
              })
            }
            renderInput={(params) => (
              <TextField
                {...params}
                placeholder={
                  selectedCodes.length === 0
                    ? "Select securities to highlight"
                    : "Add or remove securities"
                }
              />
            )}
          />
        </Box>
      )}
    </Box>
  );
}
