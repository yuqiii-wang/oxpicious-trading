/**
 * ENTITY_NAV_SOURCE — the ready-made themes source for the nav kit's
 * "entity" sec_type: the holder registry (stats.sec_holders) classified by
 * its own type / sub type — L1 holder type (fund_manager / broker / … /
 * state / individual) → L2 holder sub type (the type itself when the
 * entity is not refined, else its state_* refinement) → the entities as
 * L3 items (code = holder id, the entity's normalized name; name =
 * "<n> held"), the most securities held first — off GET
 * /api/sec-holders/entity-tree.
 *
 * A page opts into the entity scope with two lines — add "entity" to its
 * secTypes and this constant to its themesSources (the MACRO_NAV_SOURCE
 * pattern):
 *
 *   const THEMES_SOURCES = { entity: ENTITY_NAV_SOURCE };
 *   <SecNavShell secTypes={["entity"]} ... />
 *
 * A picked code is a holder id — the page reads it through
 * fetchHolderEntity (GET /api/sec-holders/entity?holder_id=…). The tree
 * has no strategy column (every entity is industry-primary) and ignores
 * the exchange filter (an entity holds on every venue; the nav hides its
 * exchange row for this scope).
 *
 * `minSecurities` (default 1 = every entity with a position) narrows the
 * tree to the entities holding positions in at least that many securities.
 *
 * `scope` (the page's All | Stock | ETF filter) narrows both that
 * admission and each item's "<n> held" count to one security type — an
 * entity's "10 held" under `etf` is ten ETFs.
 */
import {
  fetchHolderEntityTree,
  invalidateCacheForPrefix,
  type HolderEntityScope,
} from "@/lib/api-client";
import type { SecNavThemesSource } from "./types";

export const ENTITY_MIN_SECURITIES_ALL = 1;

/** The source for one "holds ≥ N securities" narrowing of the tree. */
export function entityNavSource(
  minSecurities: number = ENTITY_MIN_SECURITIES_ALL,
  scope?: HolderEntityScope,
): SecNavThemesSource {
  return {
    themes: () => fetchHolderEntityTree(minSecurities, scope),
    strategyThemes: async () => [],
    invalidate: () => invalidateCacheForPrefix("/api/sec-holders/entity-tree"),
  };
}

/** The whole registry (every entity with a position). */
export const ENTITY_NAV_SOURCE: SecNavThemesSource = entityNavSource();
