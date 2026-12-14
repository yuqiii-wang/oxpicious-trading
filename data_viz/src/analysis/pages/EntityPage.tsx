/**
 * Thin re-export so the App route can import
 * `@/analysis/pages/EntityPage` like its sibling commons pages. The actual
 * implementation lives in the `./Entity/` subdirectory (mirroring
 * EtfHoldings / Pe / MaSpread).
 */
export { default } from "./Entity";
