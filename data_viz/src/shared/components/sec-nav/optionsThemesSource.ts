/**
 * optionsThemesSource — shared SecNavThemesSource for the `options` scope.
 *
 * Options have a flat venue (SZSE / SSE / CFFEX) → underlying data setup
 * rather than a Sector/Strategy hierarchy. Wrapping the venue's underlyings
 * into one synthetic SectorNode lets useSecNav, SecClassificationNav's L3
 * chip grid, CodeSearchBar, and findItemName work unchanged without
 * rendering Sector/Strategy rows (navTree === "options").
 */
import type { SectorNode } from "@shared/types";
import {
  fetchUnderlyings,
  invalidateCacheForPrefix,
  venueToTargetType,
  type OptionsVenue,
} from "@/lib/api-client";
import { UNDERLYING_LABELS } from "@/theme/chart-palette";
import type { SecNavThemesSource } from "./types";

function normalizeVenue(exchange: string | null): OptionsVenue {
  const ex = (exchange ?? "").toUpperCase();
  if (ex === "SSE" || ex === "CFFEX") return ex;
  return "SZSE";
}

export function createOptionsThemesSource(): SecNavThemesSource {
  return {
    themes: async (exchange: string | null): Promise<SectorNode[]> => {
      const venue = normalizeVenue(exchange);
      const targetType = venueToTargetType(venue);
      const list = await fetchUnderlyings(targetType, venue);
      const items = list.map((u) => ({
        code: u.code,
        name: UNDERLYING_LABELS[u.code] ?? u.name,
      }));
      return [
        {
          sector_id: "OPTIONS",
          sector_label: "Options",
          count: items.length,
          industries: [
            {
              industry_id: "OPTIONS",
              industry_label: "Options",
              industry_slug: "options",
              count: items.length,
              items,
            },
          ],
        },
      ];
    },
    strategyThemes: async () => [],
    invalidate: () => invalidateCacheForPrefix("/api/szse-options/underlyings"),
  };
}
