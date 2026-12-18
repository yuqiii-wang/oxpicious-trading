/**
 * Small client-side formatters of the Monitor UI scope (pages under
 * src/monitor + the scope's shared components).
 */

/** Compact duration — "42s" / "12m" / "3.4h"; past a day the unit is
 *  days — "1.1d" (an "80h"-style hour count reads poorly); null → em dash. */
export function fmtAge(s: number | null): string {
  if (s == null) return "—";
  if (s < 90) return `${s}s`;
  if (s < 5400) return `${Math.round(s / 60)}m`;
  if (s < 86_400) return `${(s / 3600).toFixed(1)}h`;
  return `${(s / 86_400).toFixed(1)}d`;
}

/** Human form of the freq auto-skip window (24h / 30d / 183d). */
export function fmtPeriod(ms: number | null): string {
  if (ms == null) return "—";
  if (ms < 48 * 3600_000) return `${Math.round(ms / 3600_000)}h`;
  return `${Math.round(ms / 86400_000)}d`;
}

/** Age of ``iso`` as of the ticking ``nowMs`` (client-side, 1s cadence). */
export function liveAge(iso: string | null, nowMs: number): number | null {
  if (!iso) return null;
  return Math.max(0, Math.round((nowMs - Date.parse(iso)) / 1000));
}

/** Bytes in binary units — "812 MiB" / "1.3 GiB" (RSS / allocator counts
 *  are byte counts); 0 → "0 B"; a non-zero count under a MiB → "<1 MiB"
 *  (rounding it to "0 MiB" would read as nothing); null → em dash. */
export function fmtBytes(bytes: number | null): string {
  if (bytes == null) return "—";
  if (bytes === 0) return "0 B";
  if (bytes < 2 ** 20) return "<1 MiB";
  if (bytes < 2 ** 30) return `${Math.round(bytes / 2 ** 20)} MiB`;
  return `${(bytes / 2 ** 30).toFixed(1)} GiB`;
}

/** Percent — "12%" (or `digits` decimals, "12.3%"); null → em dash. */
export function fmtPct(pct: number | null, digits = 0): string {
  if (pct == null) return "—";
  return `${pct.toFixed(digits)}%`;
}
