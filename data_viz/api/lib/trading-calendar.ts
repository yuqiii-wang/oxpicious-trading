/**
 * The CN A-share trading calendar for the API's live boundary math —
 * the TS mirror of `_common/_holidays_and_weekdays` over the SAME
 * source of truth (`database/sql/static/holiday_calendar/cn.json`, the
 * file the Python loader reads). Used where a boundary that is pure
 * Shanghai wall-clock in Python must still land on a trading day
 * (the arrangement board's live daily-download `dueAt` — the mirror
 * of `server_cluster/monitor/arrangement.py` `_calendar_due_at`).
 * Like the Python loader, the calendar fails LOUDLY on load: a
 * silently empty calendar would flip holidays into trading days.
 */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

/** Asia/Shanghai is a fixed UTC+8 offset (no DST) — local calendar
 *  arithmetic is plain Date.UTC over the +8h-shifted fields. */
const SHANGHAI_OFFSET_MS = 8 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

interface CalendarDoc {
  holidays: Record<string, string[]>;
  adjusted_workdays: Record<string, string[]>;
}

function loadCalendar(): { holidays: Set<string>; adjustedWorkdays: Set<string> } {
  const url = new URL(
    "../../../database/sql/static/holiday_calendar/cn.json",
    import.meta.url,
  );
  let doc: CalendarDoc;
  try {
    doc = JSON.parse(readFileSync(fileURLToPath(url), "utf-8")) as CalendarDoc;
  } catch (exc) {
    throw new Error(
      `CN trading calendar unreadable (${String(exc)}) — the arrangement ` +
        `board refuses to guess trading days; fix holiday_calendar/cn.json`,
    );
  }
  const read = (group: Record<string, string[]>, what: string): Set<string> => {
    const out = new Set<string>();
    for (const [year, dates] of Object.entries(group ?? {})) {
      if (!/^\d{4}$/.test(year)) {
        throw new Error(`CN trading calendar: ${what} year key ${year} is not 4-digit`);
      }
      for (const iso of dates) {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(iso) || !iso.startsWith(year)) {
          throw new Error(
            `CN trading calendar: ${what} date ${iso} malformed or off its year key`,
          );
        }
        out.add(iso);
      }
    }
    return out;
  };
  return {
    holidays: read(doc.holidays, "holidays"),
    adjustedWorkdays: read(doc.adjusted_workdays, "adjusted_workdays"),
  };
}

const { holidays, adjustedWorkdays } = loadCalendar();

/** The Shanghai-local YYYY-MM-DD of an instant. */
function shanghaiYmd(t: number): string {
  const local = new Date(t + SHANGHAI_OFFSET_MS);
  const mm = String(local.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(local.getUTCDate()).padStart(2, "0");
  return `${local.getUTCFullYear()}-${mm}-${dd}`;
}

/** Is the Shanghai date of ``t`` an A-share trading day? Holidays are
 *  checked first, then the standard Mon-Fri weekday rule (the mirror of
 *  `_holidays_and_weekdays.is_trading_day`; adjusted workdays are empty
 *  — the market never opens on weekend 调休 make-up days). */
export function isCnTradingDayMs(t: number): boolean {
  const ymd = shanghaiYmd(t);
  if (adjustedWorkdays.has(ymd)) return true;
  if (holidays.has(ymd)) return false;
  const weekday = Date.UTC(+ymd.slice(0, 4), +ymd.slice(5, 7) - 1, +ymd.slice(8, 10));
  const day = new Date(weekday).getUTCDay();
  return day >= 1 && day <= 5;
}

/** The first instant at/after ``boundaryMs`` (same wall clock) whose
 *  Shanghai date is a trading day. UTC+8 has no DST, so +24h steps keep
 *  the HH:MM exact; 30 steps bounds the walk far past any real holiday
 *  stretch (a boundary can never sit more than a week from a trading
 *  day). A boundary that already trades is returned as-is. */
export function rollToCnTradingDayMs(boundaryMs: number): number {
  let t = boundaryMs;
  for (let steps = 0; steps < 30 && !isCnTradingDayMs(t); steps += 1) {
    t += DAY_MS;
  }
  return t;
}
