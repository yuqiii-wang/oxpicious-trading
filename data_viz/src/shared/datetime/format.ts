/**
 * Timestamp display formatters — the one place the UI turns a timestamp
 * into display text. Input is an ISO string or epoch milliseconds; all are
 * null-safe with the UI-wide "—" fallback. Time-of-day rendering is
 * 24-HOUR (`hour12: false` — user-directed 2026-12-04 "show by 24 hr not
 * 12 am/pm"; never locale am/pm), in the browser's locale digits and
 * timezone (pinned to Asia/Shanghai for the zone-tagged variants); the
 * DATE portion renders in the UI-wide yyyy-Mmm-dd display convention via
 * `fmtDate` (see ./display).
 */
import { SHANGHAI_TZ } from "./shanghai";
import { fmtDate } from "./display";

/** Anything `new Date(...)` accepts here: ISO string or epoch millis. */
export type TimestampInput = string | number;

/** Locale time only — "14:03:27". */
export function fmtTime(iso: TimestampInput | null): string {
  if (iso == null || iso === "") return "—";
  return new Date(iso).toLocaleTimeString(undefined, { hour12: false });
}

/** Date + locale time — "2026-Nov-21 14:03:27". */
export function fmtDateTime(iso: TimestampInput | null): string {
  if (iso == null || iso === "") return "—";
  return `${fmtDate(iso)} ${new Date(iso).toLocaleTimeString(undefined, {
    hour12: false,
  })}`;
}

/** Locale time with a short zone tag — "14:03:27 GMT+8". */
export function fmtTimeWithZone(iso: TimestampInput | null): string {
  if (iso == null || iso === "") return "—";
  return new Date(iso).toLocaleTimeString(undefined, {
    hour12: false,
    timeZoneName: "short",
  });
}

// Zone-pinned variants — same rendering, always in Asia/Shanghai (UTC+8),
// regardless of the browser's own timezone. Used by the monitor and config
// modules so their timestamp columns read exchange wall clock.

/** Asia/Shanghai time only — "14:03:27". */
export function fmtTimeShanghai(iso: TimestampInput | null): string {
  if (iso == null || iso === "") return "—";
  return new Date(iso).toLocaleTimeString(undefined, {
    hour12: false,
    timeZone: SHANGHAI_TZ,
  });
}

/** Asia/Shanghai date + time — "2026-Nov-21 14:03:27". */
export function fmtDateTimeShanghai(iso: TimestampInput | null): string {
  if (iso == null || iso === "") return "—";
  return `${fmtDate(iso)} ${new Date(iso).toLocaleTimeString(undefined, {
    hour12: false,
    timeZone: SHANGHAI_TZ,
  })}`;
}

/** Asia/Shanghai time with a short zone tag — "14:03:27 GMT+8". */
export function fmtTimeWithZoneShanghai(iso: TimestampInput | null): string {
  if (iso == null || iso === "") return "—";
  return new Date(iso).toLocaleTimeString(undefined, {
    hour12: false,
    timeZone: SHANGHAI_TZ,
    timeZoneName: "short",
  });
}
