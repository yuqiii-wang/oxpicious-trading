/**
 * NewsClassificationPanel — the NEWS classification, the shared nav's third
 * panel in the news scope (SecClassificationNav's `corpusPanel`). Migrated
 * out of the dataviz News page (2026-11-30, user-directed "add the 3rd
 * panel for news classification … migrate the news classification to the
 * news mode classification nav"): the news corpus's ORIGIN cascade as chip
 * rows, now rendered INSIDE the nav —
 *
 *   L1 News     — the (provider_type × news_type) CELL chips: who runs the
 *                 outlet × what it publishes (the axes only differ inside
 *                 prc_gov: 官方发布 announcements vs 央行数据 releases). A
 *                 cell pick filters the corpus to the family AND expands its
 *                 providers. The cell level is the cascade's own axis — the
 *                 page deliberately never sends it to the providers fetch
 *                 (which must return every provider to group).
 *   L2 Provider — the active cell's provider chips (a provider click loads
 *                 only that provider and re-anchors the cell), collapsed to
 *                 the curated head with the ACTIVE chip swapped in + the
 *                 更多 expander (the web family alone carries 500+ portals;
 *                 the tail lives in the scrollable cloud below).
 *   L3 Author   — the picked provider's authors, with a server-side author
 *                 search box (the zhihu family alone carries 2,600+ authors
 *                 — the head + cloud alone can't reach the tail).
 *
 * All rows share the classification nav's ChipRow chrome; provider/author
 * chips keep the prestige tooltip and — while the question bar's ONLINE
 * search is hovered / running / showing results — every chip outside
 * `isSearchEnabled` renders disabled (an unsupported source resolves to the
 * first enabled one at submit).
 *
 * The panel is PRESENTATION only: the page owns the data (the providers /
 * authors fetches), the pick-coupling effects (a cell pick drops a picked
 * source outside the cell) and the scope state; every mutation arrives as
 * a callback. The panel owns the display-side derivations (cell totals,
 * collapse splits, prestige tooltips); the cascade vocabulary they share
 * with the page's logic lives in ./newsOrigin.
 */
import { Box, Chip, CircularProgress, Stack, TextField, Tooltip, Typography } from "@mui/material";
import { ChipRow } from "./ChipRow";
import {
  CELL_KEY,
  CELL_ORDER,
  PROVIDER_TYPE_ZH,
  type NewsOriginChip,
  type OriginCell,
} from "./newsOrigin";

/** Chips visible before the 更多 expander — never render the ~570
 *  providers / 60 authors at once. */
const AUTHOR_COLLAPSED_COUNT = 8;
const PROVIDER_COLLAPSED_COUNT = 12;

/** The chip tooltip's prestige display label (prestige.label when it is a
 *  string — the curated Chinese tier label), else null. */
function prestigeLabel(prestige: Record<string, unknown> | null): string | null {
  return prestige && typeof prestige.label === "string" ? prestige.label : null;
}

/** Collapse a chip row to its top N chips with the ACTIVE chip swapped in
 *  when it falls outside the head — `hidden` is ALWAYS the tail beyond the
 *  head: collapsed it only feeds the 更多 (N) expander label, expanded the
 *  scrollable cloud below renders it. */
function collapseChips(
  chips: NewsOriginChip[],
  collapsedCount: number,
  active: string | null,
): { visible: NewsOriginChip[]; hidden: NewsOriginChip[] } {
  const head = chips.slice(0, collapsedCount);
  if (active && !head.some((c) => c.name === active)) {
    const activeChip = chips.find((c) => c.name === active);
    if (activeChip) head[head.length - 1] = activeChip;
  }
  return { visible: head, hidden: chips.slice(collapsedCount) };
}

// ---------------------------------------------------------------------------
// Panel
// ---------------------------------------------------------------------------

interface NewsClassificationPanelProps {
  /** Every provider chip row (DB-driven, prestige-ordered; the page's
   *  fetch fallback rides in) — the source for BOTH the L1 cell totals and
   *  the active cell's L2 chips. */
  providerChips: NewsOriginChip[];
  /** Top author chip rows (prestige-ordered). */
  authorChips: NewsOriginChip[];
  /** The active (provider_type × news_type) cell — null = no family filter. */
  activeCell: OriginCell | null;
  /** The picked provider (text.news.source) — null = all. */
  source: string | null;
  /** The picked author — null = all. */
  author: string | null;
  authorSearch: string | null;
  providersExpanded: boolean;
  authorsExpanded: boolean;
  /** TRUE while the question bar's ONLINE search is hovered / running /
   *  displaying results — chips outside `isSearchEnabled` render disabled. */
  disableUnsearchable: boolean;
  /** Whether a provider supports the online question search. */
  isSearchEnabled: (provider: string) => boolean;
  /** The News row's All chip — clears the whole origin filter. */
  onAllOrigin: () => void;
  onCellPick: (cell: OriginCell) => void;
  /** Resolved picks: the chip toggle passes the NEW value (null = cleared). */
  onProviderPick: (name: string | null) => void;
  onAuthorPick: (name: string | null) => void;
  onProvidersExpandedChange: (open: boolean) => void;
  onAuthorsExpandedChange: (open: boolean) => void;
  /** The author-search box; null when the trimmed input is empty. */
  onAuthorSearchChange: (value: string | null) => void;
  /** TRUE while the page's provider/author chip fetches are in flight —
   *  a small spinner trails the News cell row (stale chips stay visible;
   *  a refetch is never a silent reload). Default false. */
  loading?: boolean;
}

/** One provider/author chip: label carries the article count; the tooltip
 *  shows the curated prestige label when one exists. */
function OriginChip({
  chip,
  active,
  onPick,
  searchEnabled,
  disableUnsearchable,
}: {
  chip: NewsOriginChip;
  active: string | null;
  onPick: (name: string | null) => void;
  searchEnabled: boolean;
  disableUnsearchable: boolean;
}) {
  const tier = prestigeLabel(chip.prestige);
  return (
    <Tooltip title={tier ?? chip.name} disableHoverListener={!tier}>
      <Chip
        label={chip.count > 0 ? `${chip.name} (${chip.count})` : chip.name}
        size="small"
        color={active === chip.name ? "primary" : "default"}
        variant={active === chip.name ? "filled" : "outlined"}
        onClick={() => onPick(active === chip.name ? null : chip.name)}
        disabled={disableUnsearchable && !searchEnabled}
        sx={{
          fontSize: "0.7rem",
          "& .MuiChip-label": {
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
            maxWidth: 220,
          },
        }}
      />
    </Tooltip>
  );
}

export default function NewsClassificationPanel({
  providerChips,
  authorChips,
  activeCell,
  source,
  author,
  authorSearch,
  providersExpanded,
  authorsExpanded,
  disableUnsearchable,
  isSearchEnabled,
  onAllOrigin,
  onCellPick,
  onProviderPick,
  onAuthorPick,
  onProvidersExpandedChange,
  onAuthorsExpandedChange,
  onAuthorSearchChange,
  loading = false,
}: NewsClassificationPanelProps) {
  // L1 grouping: per-(provider_type × news_type) CELL article totals over
  // the provider list. Known cells render in their curated order; unexpected
  // combinations trail by count with the family label. Zero-count cells hide
  // unless they are the active pick.
  const cellTotals = new Map<string, number>();
  for (const c of providerChips) {
    const key = CELL_KEY({ ptype: c.ptype ?? "web", ntype: c.ntype ?? "news_article" });
    cellTotals.set(key, (cellTotals.get(key) ?? 0) + c.count);
  }
  const cellChips: Array<{ cell: OriginCell; label: string; count: number }> = (() => {
    const known = CELL_ORDER
      .map(({ cell, label }) => ({ cell, label, count: cellTotals.get(CELL_KEY(cell)) ?? 0 }))
      .filter((t) => t.count > 0 || (activeCell !== null && CELL_KEY(activeCell) === CELL_KEY(t.cell)));
    const knownKeys = new Set(known.map((t) => CELL_KEY(t.cell)));
    const extra = [...cellTotals.entries()]
      .filter(([key]) => !knownKeys.has(key))
      .map(([key, count]) => {
        const [ptype, ntype] = key.split("|");
        return {
          cell: { ptype, ntype } as OriginCell,
          label: PROVIDER_TYPE_ZH[ptype] ?? ptype,
          count,
        };
      })
      .sort((a, b) => b.count - a.count);
    return [...known, ...extra];
  })();
  // L2: the active cell's providers — collapsed to the curated head with
  // the active chip swapped in (the web family alone carries 500+ portals;
  // the tail lives behind the 更多 expander + scroll cloud).
  const providersOfCell = activeCell === null
    ? []
    : providerChips.filter(
        (c) => (c.ptype ?? "web") === activeCell.ptype && (c.ntype ?? "news_article") === activeCell.ntype,
      );
  const providerSplit = collapseChips(providersOfCell, PROVIDER_COLLAPSED_COUNT, source);
  const authorSplit = collapseChips(authorChips, AUTHOR_COLLAPSED_COUNT, author);

  // The News row's All chip is the active look only when NOTHING of the
  // origin filter is picked (it clears all of it).
  const allOriginActive = source === null && author === null && activeCell === null;

  // Bottom-up disable propagation: while online search restricts providers,
  // an L1 News cell whose providers are ALL disabled renders disabled too.
  const cellHasSearchable = new Set<string>();
  if (disableUnsearchable) {
    for (const c of providerChips) {
      if (isSearchEnabled(c.name)) {
        cellHasSearchable.add(
          CELL_KEY({ ptype: c.ptype ?? "web", ntype: c.ntype ?? "news_article" }),
        );
      }
    }
  }
  const hiddenProvidersAllDisabled =
    !providersExpanded &&
    disableUnsearchable &&
    providerSplit.hidden.every((c) => !isSearchEnabled(c.name));

  return (
    <Stack spacing={0.75}>
      {/* L1 — the (provider_type × news_type) cell chips. */}
      <ChipRow label="News" chipSize="small">
        <Chip
          label="All"
          size="small"
          color={allOriginActive ? "primary" : "default"}
          variant={allOriginActive ? "filled" : "outlined"}
          onClick={onAllOrigin}
          sx={{ fontSize: "0.7rem" }}
        />
        {cellChips.map((t) => {
          const cellDisabled = disableUnsearchable && !cellHasSearchable.has(CELL_KEY(t.cell));
          return (
            <Tooltip key={CELL_KEY(t.cell)} title={`${PROVIDER_TYPE_ZH[t.cell.ptype] ?? t.cell.ptype} × ${t.cell.ntype}`}>
              <span style={{ display: "inline-flex" }}>
                <Chip
                  label={`${t.label} (${t.count})`}
                  size="small"
                  color={activeCell !== null && CELL_KEY(activeCell) === CELL_KEY(t.cell) ? "primary" : "default"}
                  variant={activeCell !== null && CELL_KEY(activeCell) === CELL_KEY(t.cell) ? "filled" : "outlined"}
                  disabled={cellDisabled}
                  onClick={() => {
                    if (!cellDisabled) onCellPick(t.cell);
                  }}
                  sx={{ fontSize: "0.7rem" }}
                />
              </span>
            </Tooltip>
          );
        })}
        {loading && (
          <CircularProgress size={14} sx={{ alignSelf: "center", color: "text.secondary" }} />
        )}
      </ChipRow>
      {/* L2 — the active cell's providers; a click loads only that provider
          (and re-anchors the cell to its registry codes). */}
      {activeCell !== null && (
        <>
          <ChipRow label="Provider" chipSize="small">
            {providerSplit.visible.map((c) => (
              <OriginChip
                key={c.name}
                chip={c}
                active={source}
                onPick={onProviderPick}
                searchEnabled={isSearchEnabled(c.name)}
                disableUnsearchable={disableUnsearchable}
              />
            ))}
            {providerSplit.hidden.length > 0 && (
              <Chip
                label={providersExpanded ? "收起 ▴" : `更多 (${providerSplit.hidden.length})`}
                size="small"
                color="default"
                variant="outlined"
                disabled={hiddenProvidersAllDisabled}
                onClick={() => {
                  if (!hiddenProvidersAllDisabled) onProvidersExpandedChange(!providersExpanded);
                }}
                sx={{ fontSize: "0.7rem" }}
              />
            )}
            {providersOfCell.length === 0 && (
              <Typography variant="caption" sx={{ color: "text.secondary", fontSize: "0.7rem" }}>
                加载中…
              </Typography>
            )}
          </ChipRow>
          {providersExpanded && providerSplit.hidden.length > 0 && (
            <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.5, maxHeight: 180, overflowY: "auto", pl: "64px" }}>
              {providerSplit.hidden.map((c) => (
                <OriginChip
                  key={c.name}
                  chip={c}
                  active={source}
                  onPick={onProviderPick}
                  searchEnabled={isSearchEnabled(c.name)}
                  disableUnsearchable={disableUnsearchable}
                />
              ))}
            </Box>
          )}
        </>
      )}
      {/* L3 — authors of the picked provider, with the server-side author
          search box (the corpus `search` matches article text, not authors). */}
      {source !== null && authorChips.length > 0 && (
        <>
          <ChipRow label="Author" chipSize="small">
            <Chip
              label="All"
              size="small"
              color={author === null ? "primary" : "default"}
              variant={author === null ? "filled" : "outlined"}
              onClick={() => onAuthorPick(null)}
              sx={{ fontSize: "0.7rem" }}
            />
            {authorSplit.visible.map((c) => (
              <OriginChip
                key={c.name}
                chip={c}
                active={author}
                onPick={onAuthorPick}
                searchEnabled={false}
                disableUnsearchable={disableUnsearchable}
              />
            ))}
            {authorSplit.hidden.length > 0 && (
              <Chip
                label={authorsExpanded ? "收起 ▴" : `更多 (${authorSplit.hidden.length})`}
                size="small"
                color="default"
                variant="outlined"
                onClick={() => onAuthorsExpandedChange(!authorsExpanded)}
                sx={{ fontSize: "0.7rem" }}
              />
            )}
            <TextField
              size="small"
              placeholder="搜索作者…"
              value={authorSearch ?? ""}
              onChange={(e) => onAuthorSearchChange(e.target.value.trim() || null)}
              sx={{
                fontSize: "0.7rem",
                "& .MuiInputBase-input": { fontSize: "0.7rem", py: 0.25 },
                width: 160,
              }}
            />
          </ChipRow>
          {authorsExpanded && authorSplit.hidden.length > 0 && (
            <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.5, maxHeight: 180, overflowY: "auto", pl: "64px" }}>
              {authorSplit.hidden.map((c) => (
                <OriginChip
                  key={c.name}
                  chip={c}
                  active={author}
                  onPick={onAuthorPick}
                  searchEnabled={false}
                  disableUnsearchable={disableUnsearchable}
                />
              ))}
            </Box>
          )}
        </>
      )}
    </Stack>
  );
}
