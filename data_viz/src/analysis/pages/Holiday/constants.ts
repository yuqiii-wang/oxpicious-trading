/**
 * Holiday / weekend study (Commons page) — display names and number
 * formatters. The API returns the static.label_dim KEYS for a closure's
 * class and festival ('long_holiday', 'spring_festival' …); their display
 * text lives here — presentation only, the vocabulary itself stays in
 * static.label_dim (holiday_kind / holiday_name).
 */
import type { HolidayKind, HolidayName, HolidayScope } from "@shared/types";
import { fmtNum } from "@/lib/series";

export const HOLIDAY_KIND_LABEL: Record<HolidayKind, string> = {
  weekend: "Weekend",
  short_holiday: "Short holiday",
  long_holiday: "Long holiday",
};

/** The festivals as the A-share calendar prints them. */
export const HOLIDAY_NAME_CN: Record<HolidayName, string> = {
  new_year: "元旦",
  spring_festival: "春节",
  qingming: "清明",
  labour_day: "劳动节",
  dragon_boat: "端午",
  mid_autumn: "中秋",
  national_day: "国庆",
};

/** Each class's rule — the taxonomy the study buckets closures by. */
export const HOLIDAY_KIND_RULE: Record<HolidayKind, string> = {
  weekend: "Sat–Sun — no trading session closed",
  short_holiday: "1–4 closed sessions",
  long_holiday:
    "5+ closed sessions, or two holidays bridged by fewer than 5 sessions (leave days join them)",
};

/** 0 = Mon .. 4 = Fri. */
export const WEEKDAY_SHORT: readonly string[] = ["Mon", "Tue", "Wed", "Thu", "Fri"];

/** The run-scope vocabulary in words (static.label_dim 'code_scope'). */
export const CODE_SCOPE_LABEL: Record<HolidayScope, string> = {
  all: "All",
  important: "Important",
  test: "Test",
  codes: "Codes",
};

/** "春节", or "中秋 → 国庆" for a bridged long holiday. */
export function festivalLabel(
  name: HolidayName | null,
  nameTo: HolidayName | null = null,
): string {
  const first = name ? HOLIDAY_NAME_CN[name] : "holiday";
  return nameTo && nameTo !== name ? `${first} → ${HOLIDAY_NAME_CN[nameTo]}` : first;
}

/** "国庆 — long holiday". */
export function closureLabel(
  kind: HolidayKind,
  name: HolidayName | null,
  nameTo: HolidayName | null = null,
): string {
  return `${festivalLabel(name, nameTo)} — ${HOLIDAY_KIND_LABEL[kind].toLowerCase()}`;
}

/** Sessions through the coming weekend's eve (1 = Friday); null on Monday. */
export function weekendPreOffset(weekday: number): number | null {
  const offset = 5 - weekday;
  return offset >= 1 && offset <= 4 ? offset : null;
}

/** Sessions since the weekend ended (1 = Monday); null on Friday. */
export function weekendPostOffset(weekday: number): number | null {
  const offset = weekday + 1;
  return offset >= 1 && offset <= 4 ? offset : null;
}

/** A value already in percent: "+0.43%" / "-0.07%"; "—" for null. */
export function fmtSignedPct(v: number | null | undefined, digits = 2): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return (v > 0 ? "+" : "") + fmtNum(v, digits) + "%";
}

/** A 0..1 share as "50%"; "—" for null. */
export function fmtShare(v: number | null | undefined, digits = 0): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return fmtNum(v * 100, digits) + "%";
}

/** A signed fraction gap (+0.05 = 5% above the mean) as a signed percent. */
export function fmtGapPct(v: number | null | undefined, digits = 1): string {
  return fmtSignedPct(v == null ? null : v * 100, digits);
}

/** "2026-09-25 → 2026-10-07". */
export function fmtDateRange(start: string | null, end: string | null): string {
  if (!start) return "—";
  return end && end !== start ? `${start} → ${end}` : start;
}

/** "1 session" / "6 sessions". */
export function fmtSessions(n: number | null | undefined, suffix = ""): string {
  if (n == null) return "—";
  return `${n} session${n === 1 ? "" : "s"}${suffix ? ` ${suffix}` : ""}`;
}
