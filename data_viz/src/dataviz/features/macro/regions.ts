/**
 * The Macro page's region registry and its nav-selection resolver.
 *
 * The page (/dataviz/macro) is ONE classification-nav scope — `macro`: L1
 * region US 美国宏观 / GLOBAL 全球宏观 / CN 中国宏观 → L2 asset class → L3
 * series (GET /api/macro/themes) — and shows its content by the selection.
 * Each region (one L1) declares the panels it mounts and, per panel, the
 * classified series it plots (MacroPanelSpec); the resolver maps the nav
 * state to the panels to mount:
 *
 *   All (unscoped)               every region, every panel — the tree's L1 order
 *   L1 picked                    that region, every panel
 *   L2 (asset class) picked      the region's panels plotting any of the class's series
 *   L3 (series) picked / typed   the region's panels plotting that series —
 *                                the pick carries `focusCode` (the series),
 *                                which a panel may narrow to
 *
 * A pick no panel covers (a series or a class without a panel yet) falls
 * back to the next level up and says so in `note` — never a blank page.
 * Nothing here knows a series: class membership comes from the tree, panel
 * coverage from the panel declarations; the registry pairs a region with its
 * L1 and nothing more.
 */
import type { ComponentType } from "react";
import type { SectorNode } from "@shared/types";
import CnMacroRegion from "@/dataviz/features/cnmacro/CnMacroRegion";
import { CN_MACRO_PANELS } from "@/dataviz/features/cnmacro/panels";
import UsMacroRegion from "@/dataviz/features/usmacro/UsMacroRegion";
import { US_MACRO_PANELS } from "@/dataviz/features/usmacro/panels";
import GlobalMacroRegion from "./GlobalMacroRegion";
import { GLOBAL_MACRO_PANELS } from "./panels";
import type { MacroPanelSpec, MacroRegionProps } from "./types";

export interface MacroRegionSpec {
  /** The macro classification's L1 sector_id this region renders. */
  sectorId: string;
  /** The caption under the region header (the L1's tree label). */
  caption: string;
  panels: readonly MacroPanelSpec[];
  /** The region component the page mounts with the resolved panel ids. */
  Region: ComponentType<MacroRegionProps>;
}

/** Registry order = the fallback display order; with the tree loaded the
 *  page follows the tree's L1 order instead. */
export const MACRO_REGIONS: readonly MacroRegionSpec[] = [
  {
    sectorId: "US",
    caption: "Treasury yield curve · equity indices · US dollar index · overnight rates — the builds/us_macro pipeline",
    panels: US_MACRO_PANELS,
    Region: UsMacroRegion,
  },
  {
    sectorId: "GLOBAL",
    caption: "Precious metals · energy · crypto — the builds/macro pipeline",
    panels: GLOBAL_MACRO_PANELS,
    Region: GlobalMacroRegion,
  },
  {
    sectorId: "CN",
    caption: "PBoC open-market operations · policy rates (builds/bond, the policy side of the Debt page) · monthly statistics — 社会融资 / money & credit / official reserves / overseas RMB holdings (builds/pboc_stats)",
    panels: CN_MACRO_PANELS,
    Region: CnMacroRegion,
  },
];

export interface MacroNavSelection {
  sectorId: string | null;
  industrySlug: string | null;
  /** The picked (L3 chip) or typed (code search) series code. */
  code: string | null;
}

export interface MacroRegionPick {
  region: MacroRegionSpec;
  panelIds: readonly string[];
  /** The picked series when the panels were mounted BY it (the L3 pick);
   *  null for the unscoped page, an L1 / L2 pick and every fallback. */
  focusCode: string | null;
}

export interface MacroResolution {
  picks: readonly MacroRegionPick[];
  /** The fallback taken — a pick no panel covers; null when the selection
   *  resolved exactly. */
  note: string | null;
}

export interface MacroSeriesItem {
  code: string;
  name: string;
  sectorId: string;
  industrySlug: string;
}

/** Suffix-insensitive code match — the nav's own rule, so a typed "spx"
 *  IS SPX. */
const codeKey = (code: string): string =>
  code.trim().toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");

/** The tree item behind a picked / typed code: its canonical code, name and
 *  place in the tree. Null for a code the tree does not list. */
export function findMacroSeries(
  sectors: readonly SectorNode[],
  code: string,
): MacroSeriesItem | null {
  const want = codeKey(code);
  for (const sector of sectors) {
    for (const industry of sector.industries) {
      const item = industry.items.find((it) => codeKey(it.code) === want);
      if (item) {
        return {
          code: item.code,
          name: item.name,
          sectorId: sector.sector_id,
          industrySlug: industry.industry_slug,
        };
      }
    }
  }
  return null;
}

/** The tree's L1 order (the nav's chip order); regions the tree does not
 *  list keep the registry order, after the listed ones. */
function orderRegions(
  regions: readonly MacroRegionSpec[],
  sectors: readonly SectorNode[],
): MacroRegionSpec[] {
  const rank = new Map(sectors.map((s, i) => [s.sector_id, i] as const));
  return regions
    .map((region, i) => ({ region, k: rank.get(region.sectorId) ?? sectors.length + i }))
    .sort((a, b) => a.k - b.k)
    .map((entry) => entry.region);
}

const idsOf = (
  region: MacroRegionSpec,
  matches: (panel: MacroPanelSpec) => boolean,
): string[] => region.panels.filter(matches).map((p) => p.id);

export function resolveMacroRegions(
  regions: readonly MacroRegionSpec[],
  sectors: readonly SectorNode[],
  selection: MacroNavSelection,
): MacroResolution {
  // Unscoped — the "All (N)" tag: every region, every panel.
  if (!selection.sectorId) {
    return {
      picks: orderRegions(regions, sectors).map((region) => ({
        region,
        panelIds: region.panels.map((p) => p.id),
        focusCode: null,
      })),
      note: null,
    };
  }
  const region = regions.find((r) => r.sectorId === selection.sectorId);
  // An L1 the page has no region for (a scope the classification lists but
  // this page does not draw) — the page reports it.
  if (!region) return { picks: [], note: null };

  // A picked series → its canonical tree code (a typed code may differ in
  // case) and, with it, the series' own class.
  const picked = selection.code ? findMacroSeries(sectors, selection.code) : null;
  const code = picked?.code ?? selection.code;
  const seriesLabel = code ? `${picked?.name ?? code} (${code})` : "";

  // L3 — the panels plotting the picked series.
  if (code) {
    const hit = idsOf(region, (p) => p.codes.includes(code));
    if (hit.length) return { picks: [{ region, panelIds: hit, focusCode: code }], note: null };
  }

  // L2 — the panels plotting any series of the picked class.
  const industrySlug = picked?.industrySlug ?? selection.industrySlug;
  const industry = sectors
    .find((s) => s.sector_id === region.sectorId)
    ?.industries.find((i) => i.industry_slug === industrySlug);
  if (industry) {
    const classCodes = new Set(industry.items.map((it) => it.code));
    const hit = idsOf(region, (p) => p.codes.some((c) => classCodes.has(c)));
    if (hit.length) {
      return {
        picks: [{ region, panelIds: hit, focusCode: null }],
        note: code ? `No panel plots ${seriesLabel} yet — showing its class instead.` : null,
      };
    }
  }

  // L1 — the whole region.
  const classLabel = industry?.industry_label.split("  ")[0] ?? "";
  return {
    picks: [{ region, panelIds: region.panels.map((p) => p.id), focusCode: null }],
    note: code
      ? `No panel plots ${seriesLabel} yet — showing the whole region instead.`
      : industry
        ? `No panel plots the ${classLabel} class's series yet — showing the whole region instead.`
        : null,
  };
}
