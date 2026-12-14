/**
 * useExclusiveOpen — the accordion state behind a horizontal row of
 * expansion buttons (the DataViz baseline panels' row under the chart:
 * Composition / Issuer / Holders / Index → ETF → Feeder Fund on the ETF
 * panel; Issuer / Holders on the stock panel).
 *
 * AT MOST ONE panel is open: clicking a folded panel opens it AND folds
 * whichever panel was open; clicking the open one folds it (none open).
 * It replaces the older per-panel booleans, which let every expansion
 * stay open at once and stacked their card heights (user-directed
 * 2026-12-05: the buttons are exclusive — one click auto-folds the rest).
 *
 * Returns `[openKey, toggle, closeAll]`:
 *   openKey  — the one open panel's key, or null when all are folded
 *   toggle   — `toggle(key)`: opens `key` (folding the others), or folds
 *              it when it is already the open one
 *   closeAll — folds every panel (a code / data switch resets the row)
 */
import { useCallback, useState } from "react";

export function useExclusiveOpen<K extends string>(): [
  K | null,
  (key: K) => void,
  () => void,
] {
  const [openKey, setOpenKey] = useState<K | null>(null);
  const toggle = useCallback((key: K) => {
    setOpenKey((current) => (current === key ? null : key));
  }, []);
  const closeAll = useCallback(() => setOpenKey(null), []);
  return [openKey, toggle, closeAll];
}
