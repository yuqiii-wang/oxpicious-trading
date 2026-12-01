/**
 * useSecNav — shared hook for analysis pages' classification navigation.
 *
 * Encapsulates the state + handlers that every analysis page needs to wire up
 * SecClassificationNav (the same role useStrategyNav plays for strategy pages):
 *   • sec_type toggle state (etf / index / stock)
 *   • L1 sector / L2 industry selection (LEFT column)
 *   • parallel strategy → theme selection (RIGHT column, mutually exclusive
 *     with the LEFT column)
 *   • exchange filter
 *   • code search (resolves a code against BOTH trees)
 *   • L3 security-chip selection
 *   • loading of the two trees via the page-supplied themes endpoints, with
 *     pruning of stale selections and a refresh cycle
 *
 * A page only supplies its own themes endpoints per sec_type:
 *   const nav = useSecNav({ themesSources: THEMES_SOURCES, ... });
 * then renders <SecNavShell nav={nav} ...>{content}</SecNavShell>.
 *
 * The "debt" sec_type is a scope (see SecNavSecType), not a security type:
 * its source serves the ChinaBond yield-curve classification tree, and the
 * exchange filter does not apply to it (a curve has no listing venue).
 *
 * The CODE SCOPE (isCodeAllowed, opt-in): a page whose analysis covers only
 * part of its tree — the Debt tab's Equity-Bond Premium reads the
 * broad-market flagship indices alone — gates the nav to that universe.
 * The gate runs HERE, once: a refused L3 chip renders disabled
 * (SecClassificationNav's isItemAllowed, forwarded by SecNavShell), and the
 * three ways around the chips — the code search, an item pick, an external
 * code jump — are refused with `refusal` (the current pick stands).
 */
import { useEffect, useMemo, useState } from "react";
import { findCodeInThemes, findCodeInStrategyThemes } from "@/components/CodeSearchBar";
import type { SectorNode, StrategyNode } from "@shared/types";
import type { SecNavSecType, SecNavState, UseSecNavOptions } from "./types";

/** Suffix-insensitive code match (000001.SZ ≙ 000001). */
function normCode(code: string): string {
  return code.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");
}

export function useSecNav(options: UseSecNavOptions): SecNavState {
  const {
    themesSources,
    defaultSecType = "index",
    dataLabel = "classification",
    onInvalidateCache,
    isCodeAllowed,
    codeRefusedMessage = "Outside this page's scope",
    selection,
    pick,
  } = options;

  const [secType, setSecTypeState] = useState<SecNavSecType>(defaultSecType);
  const [sectorId, setSectorId] = useState<string | null>(null);
  const [industrySlug, setIndustrySlug] = useState<string | null>(null);
  const [exchange, setExchange] = useState<string | null>("PRIMARY");
  const [strategies, setStrategies] = useState<StrategyNode[]>([]);
  const [strategyId, setStrategyId] = useState<string | null>(null);
  const [themeSlug, setThemeSlug] = useState<string | null>(null);
  const [sectors, setSectors] = useState<SectorNode[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [searchCode, setSearchCode] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const isDebt = secType === "debt";
  const isText = secType === "text";

  /** The code scope: a code passes when the page sets no gate or the
   *  predicate admits it. */
  const codeAllowed = (code: string): boolean =>
    !isCodeAllowed || isCodeAllowed(code);
  /** Refuse a code the scope excludes — reported as `refusal` (never as a
   *  load `error`: the page's current pick and content stand). */
  const refuseCode = (code: string): void => {
    setRefusal(`${codeRefusedMessage}: ${code}`);
  };

  // ---- Reset selection when secType changes -------------------------------
  // Wipes the trees + selection so the user never sees stale data from the
  // other sec_type while the new sec_type's trees are loading. Done
  // SYNCHRONOUSLY inside setSecType (one batched render) — an effect keyed
  // on secType would only run a render later, and child effects run before
  // parent effects: useNavDefaults (inside SecClassificationNav) would then
  // validate the OLD tree against the NEW itemKind in that transient render
  // and consume its once-guard on a wrong match, blocking the real default
  // when the new trees land. (The old code pick riding the switch also fired
  // doomed scope fetches, e.g. `sec_type=all&code=BANKS`.) secType changes
  // ONLY through this setter, so this is the complete reset.
  const setSecType = (t: SecNavSecType) => {
    setSecTypeState(t);
    setSectors([]);
    setStrategies([]);
    setError(null);
    setRefusal(null);
    setSectorId(null);
    setIndustrySlug(null);
    setExchange("PRIMARY");
    setStrategyId(null);
    setThemeSlug(null);
    setSearchCode(null);
  };

  // ---- Load the two navigation trees whenever secType/exchange changes or
  //      refresh is bumped. Both are fetched in parallel; stale sector/
  //      strategy selections that no longer exist in the filtered tree are
  //      pruned (e.g. switching exchange may drop the active sector). No
  //      page-level default — SecClassificationNav handles auto-selecting the
  //      default per sec_type via its own DEFAULTS_BY_KIND map.
  useEffect(() => {
    const source = themesSources[secType];
    if (!source) {
      setSectors([]);
      setStrategies([]);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    // The yield-curve tree has no listing venue (its exchange row is
    // hidden), so the debt source is always asked for the unfiltered tree —
    // same for the text corpus (an article has no listing venue either).
    const treeExchange = isDebt || isText ? null : exchange;
    Promise.all([source.themes(treeExchange), source.strategyThemes(treeExchange)])
      .then(([t, st]) => {
        if (cancelled) return;
        setSectors(t);
        setStrategies(st);
        if (sectorId && !t.some((s) => s.sector_id === sectorId)) {
          setSectorId(null);
          setIndustrySlug(null);
        }
        if (strategyId && !st.some((s) => s.sector_id === strategyId)) {
          setStrategyId(null);
          setThemeSlug(null);
        }
        setLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // themesSources is a module-level constant per page; sectorId/strategyId
    // are read only for the stale-selection prune (same idiom as the pages).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [secType, exchange, refreshKey]);

  // ---- Code search: resolve against BOTH the industry tree (LEFT column)
  //      and the strategy tree (RIGHT column). If found in the industry tree,
  //      sector/industry highlights are set; if found in the strategy tree,
  //      strategy/theme highlights are set. Shows an error if not found.
  //      The scope gate runs on the MATCHED TREE ITEM's code — a typed
  //      suffixed form ("000300.SS") is tested as the bare item it resolved
  //      to, exactly like the chip.
  const handleSearch = (code: string) => {
    const foundIndustry = findCodeInThemes(sectors, code);
    if (foundIndustry) {
      if (!codeAllowed(foundIndustry.code)) {
        refuseCode(foundIndustry.code);
        return;
      }
      setError(null);
      setRefusal(null);
      setStrategyId(null);
      setThemeSlug(null);
      setSectorId(foundIndustry.sectorId);
      setIndustrySlug(foundIndustry.industrySlug);
      setSearchCode(code);
      return;
    }
    const foundStrategy = findCodeInStrategyThemes(strategies, code);
    if (foundStrategy) {
      if (!codeAllowed(foundStrategy.code)) {
        refuseCode(foundStrategy.code);
        return;
      }
      setError(null);
      setRefusal(null);
      setSectorId(null);
      setIndustrySlug(null);
      setStrategyId(foundStrategy.strategyId);
      setThemeSlug(foundStrategy.themeSlug);
      setSearchCode(code);
      return;
    }
    setError(`Code not found in ${secType.toUpperCase()} ${dataLabel} data: ${code}`);
    setSearchCode(null);
  };

  // Clearing the search also clears a scope refusal (the chip's "x" is the
  // way back from a refused lookup while a pick is still active).
  const handleClearSearch = () => {
    setSearchCode(null);
    setRefusal(null);
  };

  /** Set the active code DIRECTLY, without classification-tree
   *  resolution — for external jumps (e.g. a search that
   *  resolves a code which exists in the data universe but not in the
   *  nav trees; the chart / table panels key on the code alone). Clears
   *  the nav error; leaves the tree highlights untouched. A code outside
   *  the page's scope is refused like a searched one. */
  const handleCodeJump = (code: string) => {
    if (!codeAllowed(code)) {
      refuseCode(code);
      return;
    }
    setError(null);
    setRefusal(null);
    setSearchCode(code);
  };

  // Mutual exclusivity: selecting in the LEFT column clears the RIGHT column
  // (and vice versa) — unless the SELECTION joins the columns (`pair` and
  // `multi`+`pick:"both"` let both contribute to one merged view). Unset
  // selection = "single" (the classic exclusive columns). Clicking a chip
  // exits search mode and browses normally.
  const crossClears =
    selection === undefined ||
    selection === "single" ||
    (selection === "multi" && pick === "items");
  const handleSectorChange = (id: string | null) => {
    setSearchCode(null);
    setSectorId(id);
    if (id && crossClears) {
      setStrategyId(null);
      setThemeSlug(null);
    }
  };
  const handleIndustryChange = (slug: string | null) => {
    setSearchCode(null);
    setIndustrySlug(slug);
  };
  const handleStrategyChange = (id: string | null) => {
    setSearchCode(null);
    setStrategyId(id);
    if (!id) setThemeSlug(null);
    if (id && crossClears) {
      setSectorId(null);
      setIndustrySlug(null);
    }
  };
  const handleThemeChange = (slug: string | null) => {
    setSearchCode(null);
    setThemeSlug(slug);
  };
  const handleExchangeChange = (ex: string | null) => {
    setSearchCode(null);
    setExchange(ex);
  };

  const onItemSelected = (code: string) => {
    // A chip outside the code scope is already disabled — this covers the
    // handlers that reach it another way (a default pick, a stale chip).
    if (!codeAllowed(code)) return;
    setError(null);
    setRefusal(null);
    setSearchCode(code);
  };
  const onClearItemSelection = () => {
    setSearchCode(null);
  };

  const refresh = () => {
    onInvalidateCache?.();
    themesSources[secType]?.invalidate?.();
    setRefreshKey((k) => k + 1);
  };

  // ---- Active selection label (used in page subtitles) ---------------------
  const headerLabel = useMemo(() => {
    const activeSector = sectors.find((s) => s.sector_id === sectorId);
    const activeIndustry = activeSector?.industries.find(
      (i) => i.industry_slug === industrySlug,
    );
    const activeStrategy = strategies.find((s) => s.sector_id === strategyId);
    const activeTheme = activeStrategy?.industries.find(
      (t) => t.industry_slug === themeSlug,
    );
    return activeIndustry
      ? `${activeSector?.sector_label ?? ""} / ${activeIndustry.industry_label}`
      : activeSector
        ? `${activeSector.sector_label} (All)`
        : activeTheme
          ? `${activeStrategy?.sector_label ?? ""} / ${activeTheme.industry_label}`
          : activeStrategy
            ? `${activeStrategy.sector_label} (All)`
            : "Select a sector or strategy";
  }, [sectors, strategies, sectorId, industrySlug, strategyId, themeSlug]);

  // Display name for a code across BOTH trees (industry tree first).
  const findItemName = (code: string): string | undefined => {
    const want = normCode(code);
    for (const s of sectors) {
      for (const ind of s.industries) {
        const hit = ind.items.find((it) => normCode(it.code) === want);
        if (hit) return hit.name;
      }
    }
    for (const strat of strategies) {
      for (const th of strat.industries) {
        const hit = th.items.find((it) => normCode(it.code) === want);
        if (hit) return hit.name;
      }
    }
    return undefined;
  };

  return {
    sectors,
    strategies,
    loading,
    error,
    refusal,
    isCodeAllowed,
    codeRefusedMessage,
    secType,
    sectorId,
    industrySlug,
    exchange,
    strategyId,
    themeSlug,
    searchCode,
    setSecType,
    handleSearch,
    handleClearSearch,
    handleCodeJump,
    handleSectorChange,
    handleIndustryChange,
    handleStrategyChange,
    handleThemeChange,
    handleExchangeChange,
    onItemSelected,
    onClearItemSelection,
    refresh,
    refreshKey,
    headerLabel,
    findItemName,
  };
}
