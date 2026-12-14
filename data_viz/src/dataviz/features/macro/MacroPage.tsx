/**
 * Macro page (/dataviz/macro) — the DataViz home of the macro
 * classification scope: ONE page for the US / Global / CN macro series,
 * its content shown by the classification nav (user-directed 2026-12-04
 * "merge the three cn us global macro as one macro in data viz UI, then
 * classification nav show scope macro by which to dynamically show the
 * content" — it replaces the former Global Macro / US Macro / CN Macro
 * tabs; /dataviz/usmacro and /dataviz/cnmacro redirect here).
 *
 * The nav kit (useSecNav + SecNavShell) renders the `macro` tree — L1
 * region US 美国宏观 / GLOBAL 全球宏观 / CN 中国宏观 → L2 asset class → L3
 * series (GET /api/macro/themes, MACRO_NAV_SOURCE) — in its unscoped
 * `allowAll` mode: the page opens on "All (N)" with nothing pre-selected.
 * ./regions.ts maps the selection to the panels to mount:
 *
 *   All (N)                        every region stacked, the nav's L1 order
 *   L1 picked                      that region — all its panels
 *   L2 (asset class) picked        the region's panels plotting that class's series
 *   L3 (series) picked / searched  the panel plotting that series
 *
 * Each region owns its data and its chart group (usmacro / macro / cnmacro
 * — different calendars, so the slider and the crosshair sync stay INSIDE a
 * region) and declares which classified series its panels plot; nothing
 * else on this page knows a code. One Refresh (the shell's) refreshes
 * everything: onInvalidateCache wipes the panel caches, the nav reloads the
 * tree, and `refreshKey` re-runs every mounted region's fetches. A region
 * is keyed by its visible panel set so its charts (re)mount together on one
 * default window — a chart re-joining a zoomed region would otherwise open
 * unzoomed beside zoomed siblings.
 */
import { useMemo, useRef } from "react";
import { Alert, Box, Stack, Typography } from "@mui/material";
import { invalidateCacheForPrefix, invalidateCacheForUrl } from "@/lib/api-client";
import { useChartWidth } from "@/shared/charts/useChartWidth";
import {
  MACRO_NAV_SOURCE,
  SecNavShell,
  useSecNav,
  type SecNavState,
} from "@/shared/components/sec-nav";
import { findMacroSeries, MACRO_REGIONS, resolveMacroRegions } from "./regions";

/** The panel caches behind the three regions — ONE entry per endpoint
 *  family; the nav's Refresh wipes them right before `refreshKey` re-runs
 *  the fetches (the tree's own cache rides MACRO_NAV_SOURCE.invalidate). */
function invalidatePanelCaches(): void {
  invalidateCacheForUrl("/api/macro"); // Global daily bars
  invalidateCacheForUrl("/api/usmacro"); // US treasury curve
  invalidateCacheForPrefix("/api/usmacro/index"); // US equity indices + dollar index
  invalidateCacheForUrl("/api/usmacro/rates"); // US overnight rates
  invalidateCacheForUrl("/api/debt"); // CN PBoC panels (/api/debt/oma is the strip's own refresh)
  invalidateCacheForPrefix("/api/pboc"); // CN PBoC monthly statistics
}

/** The subtitle's scope — the nav's label for a region / class pick, the
 *  series for an L3 pick, the unscoped total otherwise. */
function scopeLabel(nav: SecNavState, total: number): string {
  if (nav.searchCode) {
    const series = findMacroSeries(nav.sectors, nav.searchCode);
    const label = series ? `${series.name} (${series.code})` : nav.searchCode;
    return nav.sectorId ? `${nav.headerLabel} / ${label}` : label;
  }
  return nav.sectorId ? nav.headerLabel : `All (${total})`;
}

function RegionHeader({ title, caption }: { title: string; caption: string }) {
  return (
    <Box sx={{ mt: 1 }}>
      <Typography variant="h6" sx={{ fontWeight: 700 }}>
        {title}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        {caption}
      </Typography>
    </Box>
  );
}

export default function MacroPage() {
  // Single scope ("macro"), unscoped mode: no default pick, the L1 "All (N)"
  // tag, the code search matching the tree case-insensitively.
  const nav = useSecNav({
    themesSources: { macro: MACRO_NAV_SOURCE },
    defaultSecType: "macro",
    onInvalidateCache: invalidatePanelCaches,
  });
  // Page content width → the regions' width-adaptive date ticks.
  const rootRef = useRef<HTMLDivElement>(null);
  const chartWidth = useChartWidth(rootRef);

  const { picks, note } = useMemo(
    () => resolveMacroRegions(MACRO_REGIONS, nav.sectors, {
      sectorId: nav.sectorId,
      industrySlug: nav.industrySlug,
      code: nav.searchCode,
    }),
    [nav.sectors, nav.sectorId, nav.industrySlug, nav.searchCode],
  );
  const total = useMemo(
    () => nav.sectors.reduce((n, s) => n + s.count, 0),
    [nav.sectors],
  );

  return (
    <SecNavShell
      nav={nav}
      title="Macro"
      allowAll
      subtitle={`${scopeLabel(nav, total)} — US 美国宏观 · GLOBAL 全球宏观 · CN 中国宏观: pick a region, an asset class or a series to narrow the panels`}
      errorPrefix="macro classification"
      refreshTooltip="Refresh every macro panel and the classification (bypass cache)"
    >
      <Stack spacing={2} ref={rootRef}>
        {note && <Alert severity="info">{note}</Alert>}
        {picks.length === 0 && (
          <Alert severity="warning">No macro panels for this region.</Alert>
        )}
        {picks.map(({ region, panelIds, focusCode }) => {
          const title =
            nav.sectors.find((s) => s.sector_id === region.sectorId)?.sector_label
            ?? region.sectorId;
          return (
            <Box key={`${region.sectorId}:${panelIds.join("|")}`}>
              <RegionHeader title={title} caption={region.caption} />
              <region.Region
                panelIds={panelIds}
                chartWidth={chartWidth}
                refreshKey={nav.refreshKey}
                focusCode={focusCode}
              />
            </Box>
          );
        })}
      </Stack>
    </SecNavShell>
  );
}
