/**
 * scopeTextCorpus — the classification nav's TEXT-CORPUS tree shape (the
 * news / AI-QA scope): the Sector/Strategy trees rendered ALWAYS (never
 * folded — 2026-11-30, user-directed "do not fold sector nor strategy, but
 * add scope to do filter": the page's Scope row picks which classification
 * family does the filtering), each L1 row leading with an "All (N)" tag —
 * the unscoped pick that clears both columns and stays filled while
 * neither holds an L1 pick (an L1 chip cannot be un-picked by re-clicking,
 * so without the tag the corpus scope could never return to the unscoped
 * view) — with the corpus classification panel (the page's `corpusPanel`,
 * e.g. the news origin cascade NewsClassificationPanel) BENEATH them, and
 * no exchange row / L3 row.
 */
import SecClassificationNavBase from "./SecClassificationNavBase";
import type { NavDerived } from "./navDerived";

export default function ScopeTextCorpus({ d }: { d: NavDerived }) {
  return (
    <SecClassificationNavBase d={d}>
      {/* The corpus trees — Sector → Industry beside Strategy → Theme
          (the RIGHT column drops out when the tree has none). */}
      {d.treesBlock}
      {/* The corpus classification — the news origin cascade — beneath
          the always-visible trees. */}
      {d.corpusPanel}
      {d.navRows}
    </SecClassificationNavBase>
  );
}
