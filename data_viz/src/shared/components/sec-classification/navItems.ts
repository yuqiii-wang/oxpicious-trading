/**
 * collectActiveItems — the nav's L3 item collection: which security items
 * the active L1/L2 selection shows. Pure function split out of
 * SecClassificationNav.tsx (2026-10-20, >900-line split); the nav memoizes
 * over its inputs.
 */
import type { SectorNode, StrategyNode } from "@shared/types";

export interface ActiveItemsArgs {
  activeColumn: "industry" | "strategy";
  activeSector: SectorNode | null;
  activeStrategy: StrategyNode | null;
  industrySlug: string | null;
  themeSlug: string | null;
  multiSelect: boolean;
  selectedIndustrySlugs: string[];
  mutuallyExclusive: boolean;
}

export interface ActiveNavItem {
  code: string;
  name: string;
  industryId: string;
}

/** One node's items as L3 rows, each code once (first listing wins). */
function dedupeByCode(
  items: ReadonlyArray<{ code: string; name: string }>,
  industryId: string,
): ActiveNavItem[] {
  const seen = new Set<string>();
  const out: ActiveNavItem[] = [];
  for (const it of items) {
    if (!seen.has(it.code)) {
      seen.add(it.code);
      out.push({ code: it.code, name: it.name, industryId });
    }
  }
  return out;
}

export function collectActiveItems(args: ActiveItemsArgs): ActiveNavItem[] {
  const {
    activeColumn,
    activeSector,
    activeStrategy,
    industrySlug,
    themeSlug,
    multiSelect,
    selectedIndustrySlugs,
    mutuallyExclusive,
  } = args;

  // Helper: collect strategy-theme items (de-duplicated by code).
  const collectStrategyItems = (): ActiveNavItem[] => {
    if (!activeStrategy) return [];
    if (themeSlug) {
      const theme = activeStrategy.industries.find((t) => t.industry_slug === themeSlug);
      // one pass over the theme's items — a code the tree lists twice
      // within one theme (the stock tree carries such rows) shows once
      return theme ? dedupeByCode(theme.items, theme.industry_id) : [];
    }
    const seen = new Set<string>();
    const all: ActiveNavItem[] = [];
    for (const th of activeStrategy.industries) {
      for (const it of th.items) {
        if (!seen.has(it.code)) {
          seen.add(it.code);
          all.push({ code: it.code, name: it.name, industryId: th.industry_id });
        }
      }
    }
    return all;
  };

  // Helper: collect industry items from the active sector (de-duplicated).
  const collectIndustryItems = (): ActiveNavItem[] => {
    if (!activeSector) return [];
    if (multiSelect && selectedIndustrySlugs.length > 0) {
      const selectedSlugs = new Set(selectedIndustrySlugs);
      const seen = new Set<string>();
      const all: ActiveNavItem[] = [];
      for (const ind of activeSector.industries) {
        if (!selectedSlugs.has(ind.industry_slug)) continue;
        for (const it of ind.items) {
          if (!seen.has(it.code)) {
            seen.add(it.code);
            all.push({ code: it.code, name: it.name, industryId: ind.industry_id });
          }
        }
      }
      return all;
    }
    if (industrySlug) {
      const ind = activeSector.industries.find((i) => i.industry_slug === industrySlug);
      // same de-duplication as the all-industries branch below
      return ind ? dedupeByCode(ind.items, ind.industry_id) : [];
    }
    const seen = new Set<string>();
    const all: ActiveNavItem[] = [];
    for (const ind of activeSector.industries) {
      for (const it of ind.items) {
        if (!seen.has(it.code)) {
          seen.add(it.code);
          all.push({ code: it.code, name: it.name, industryId: ind.industry_id });
        }
      }
    }
    return all;
  };

  // Mutually-exclusive selection (default): only the active column's items.
  if (mutuallyExclusive) {
    if (activeColumn === "strategy") return collectStrategyItems();
    return collectIndustryItems();
  }

  // Non-exclusive selection: union of BOTH columns' items (de-duplicated).
  const seen = new Set<string>();
  const all: ActiveNavItem[] = [];
  for (const it of collectIndustryItems()) {
    if (!seen.has(it.code)) { seen.add(it.code); all.push(it); }
  }
  for (const it of collectStrategyItems()) {
    if (!seen.has(it.code)) { seen.add(it.code); all.push(it); }
  }
  return all;
}
