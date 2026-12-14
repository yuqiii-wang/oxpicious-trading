/**
 * PositionStrip — where the latest studied session sits in the holiday
 * calendar, as the shared StepStrip chain: the previous public holiday →
 * the latest session (its place in the weekly cycle) → the next public
 * holiday. Each tile also prints what the closure profiles measured for
 * that position — the "what usually happens from here" read.
 */
import { useMemo } from "react";
import StepStrip, { type StepTile } from "@/shared/components/step-strip/StepStrip";
import { fmtNum } from "@/lib/series";
import type {
  HolidayOverviewResponse,
  HolidayProfileCell,
  HolidayScopeRow,
} from "@shared/types";
import {
  CODE_SCOPE_LABEL,
  HOLIDAY_KIND_LABEL,
  WEEKDAY_SHORT,
  closureLabel,
  fmtDateRange,
  fmtGapPct,
  fmtSessions,
  fmtShare,
  fmtSignedPct,
  weekendPostOffset,
  weekendPreOffset,
} from "./constants";

interface Props {
  overview: HolidayOverviewResponse;
  profile: readonly HolidayProfileCell[];
  /** The farthest session offset the profiles carry on each side. */
  window: number;
  /** The active slice's size + span (its scopes row). */
  slice: HolidayScopeRow | null;
}

/** What the profiles measured at one (class, side, offset) position. */
function readLine(label: string, cell: HolidayProfileCell | undefined): string {
  if (!cell) return `${label}: no profile bucket`;
  return (
    `${label} read — median ${fmtSignedPct(cell.ret_median)}, up ${fmtShare(cell.ret_up_rate)}, `
    + `turnover ${fmtGapPct(cell.amt_vs_ma20_median)} `
    + `(${cell.n_sessions} sessions · ${fmtNum(cell.codes_median, 0)} codes)`
  );
}

/** The tile's supporting lines — blank ones dropped (the strip keys them). */
const detailOf = (lines: Array<string | false | null>): string[] =>
  lines.filter((line): line is string => typeof line === "string" && line.length > 0);

export default function PositionStrip({ overview, profile, window, slice }: Props) {
  const tiles = useMemo<StepTile[]>(() => {
    const cell = (
      kind: HolidayProfileCell["kind"],
      side: HolidayProfileCell["side"],
      offset: number,
    ) => profile.find((c) => c.kind === kind && c.side === side && c.offset === offset);

    const prev = overview.prev;
    const next = overview.next;
    const weekday = Math.min(Math.max(overview.weekday, 0), 4);
    const preWeekend = weekendPreOffset(weekday);
    const postWeekend = weekendPostOffset(weekday);

    // The session's place in the weekly cycle (Friday = the eve of the
    // weekend, Monday = the first session back; mid-week sits on both sides
    // — the pre side is the nearer closure, so it reads first).
    let cycle = "outside the trading week";
    let weekendLabel = "weekend";
    if (preWeekend != null) {
      cycle =
        postWeekend != null
          ? `T+${postWeekend} since the weekend · T-${preWeekend} before the next one`
          : preWeekend === 1
            ? "the eve of the weekend (T-1)"
            : `T-${preWeekend} before the weekend`;
      weekendLabel = `weekend T-${preWeekend}`;
    } else if (postWeekend != null) {
      cycle =
        postWeekend === 1
          ? "the first session after the weekend (T+1)"
          : `T+${postWeekend} since the weekend`;
      weekendLabel = `weekend T+${postWeekend}`;
    }
    const weekendCell =
      preWeekend != null
        ? cell("weekend", "pre", preWeekend)
        : postWeekend != null
          ? cell("weekend", "post", postWeekend)
          : undefined;

    const bridged = (blocks: number | null): string =>
      blocks != null && blocks > 1 ? ` · bridged across ${blocks} holidays` : "";

    const holidayDetail: string[] = [];
    if (next) {
      holidayDetail.push(
        `${fmtDateRange(next.start_date, next.end_date)} · ${fmtSessions(next.closed_sessions, "closed")}`
          + `${bridged(next.blocks)}${next.first_session_back ? ` · back ${next.first_session_back}` : ""}`,
      );
      if (overview.to_offset != null) {
        holidayDetail.push(fmtSessions(overview.to_offset, "through its eve"));
      }
      if (overview.to_offset != null && overview.to_offset <= window) {
        holidayDetail.push(
          readLine(
            `${HOLIDAY_KIND_LABEL[next.kind].toLowerCase()} T-${overview.to_offset}`,
            cell(next.kind, "pre", overview.to_offset),
          ),
        );
      } else {
        holidayDetail.push(
          `beyond the ${window}-session profile window — no closure effect is measured this far out`,
        );
      }
    }

    return [
      {
        step: "PREVIOUS HOLIDAY",
        link: "the last public holiday",
        headline: prev ? closureLabel(prev.kind, prev.name, prev.name_to) : "none in the calendar",
        detail: prev
          ? detailOf([
              `${fmtDateRange(prev.start_date, prev.end_date)} · ${fmtSessions(prev.closed_sessions, "closed")}${bridged(prev.blocks)}`,
              overview.from_offset != null && fmtSessions(overview.from_offset, "since it ended"),
            ])
          : ["no public holiday lies before the latest session inside the calendar"],
        info: {
          title: "Previous public holiday",
          description:
            "The last closure of the public-holiday calendar before the latest studied session, with its class and how many sessions have traded since it ended. Weekends are not counted here — the latest session's own weekday places it in the weekly cycle.",
        },
      },
      {
        step: "LATEST SESSION",
        link: "where the study stands",
        headline: `${WEEKDAY_SHORT[weekday]} ${overview.latest_session}`,
        detail: detailOf([
          cycle,
          slice &&
            `${slice.sec_type} · ${CODE_SCOPE_LABEL[slice.scope]} scope · ${slice.first_date ?? ""} → ${slice.last_date ?? ""}`,
          readLine(weekendLabel, weekendCell),
        ]),
        info: {
          title: "The latest studied session",
          description:
            "The newest session the weekly run holds for this slice. Its weekday places it in the weekly cycle (T-1 = Friday, the eve of the weekend; T+1 = Monday, the first session back), and the weekend read is what the closure profiles measured at that position.",
        },
      },
      {
        step: "NEXT HOLIDAY",
        link: "the next public holiday",
        headline: next ? closureLabel(next.kind, next.name, next.name_to) : "none ahead in the calendar",
        detail: next ? holidayDetail : ["the published calendar holds no public holiday after the latest session"],
        info: {
          title: "Next public holiday",
          description:
            "The next public-holiday closure with its class, length and first session back, and how many sessions remain through its eve. Inside the profile window, the read is what the closure profiles measured at that offset of that class.",
        },
      },
    ];
  }, [overview, profile, window, slice]);

  return <StepStrip tiles={tiles} />;
}
