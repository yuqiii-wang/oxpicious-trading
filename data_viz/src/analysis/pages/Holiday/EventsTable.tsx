/**
 * EventsTable — every public-holiday event with the slice's measured
 * windows on each side, on the shared ExpandedTable (header filters on
 * the festival / class / date, layered "sessions before" / "sessions
 * after" header groups). A row click PICKS the event — the timeline
 * chart frames its closure; clicking the picked row again drops the pick.
 */
import { useMemo } from "react";
import { Typography } from "@mui/material";
import ExpandedTable, { type ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import type { HolidayEventRow } from "@shared/types";
import { deltaColor } from "@/theme/chart-palette";
import {
  HOLIDAY_KIND_LABEL,
  festivalLabel,
  fmtDateRange,
  fmtGapPct,
  fmtSessions,
  fmtShare,
  fmtSignedPct,
} from "./constants";

interface Props {
  /** Newest first. */
  events: readonly HolidayEventRow[];
  /** The window each side the events view measured (sessions). */
  window: number;
  /** The picked event's start_date (null = none picked). */
  selectedStart: string | null;
  onSelect: (start: string | null) => void;
  filterScopeDeps?: unknown[];
}

/** A holiday the data has not reached yet — no session before its eve. */
const isAhead = (r: HolidayEventRow): boolean => r.n_pre == null && r.n_post == null;

/** A signed reading in its up/down color; "—" when unmeasured, a
 *  trailing * when the data did not complete the window. */
function Signed({
  v,
  format = fmtSignedPct,
  partial = false,
}: {
  v: number | null;
  format?: (v: number) => string;
  partial?: boolean;
}) {
  if (v == null) {
    return (
      <Typography component="span" color="text.disabled">
        —
      </Typography>
    );
  }
  const color = deltaColor(v);
  return (
    <Typography component="span" sx={{ fontWeight: 600, ...(color ? { color } : {}) }}>
      {format(v)}
      {partial ? "*" : null}
    </Typography>
  );
}

export default function EventsTable({
  events,
  window,
  selectedStart,
  onSelect,
  filterScopeDeps,
}: Props) {
  const columns = useMemo<ExpandedTableColumn<HolidayEventRow>[]>(() => {
    const incomplete = (n: number | null): boolean => n != null && n < window;
    const name = (r: HolidayEventRow): string => festivalLabel(r.name, r.name_to);
    const windowNote = `* the data does not complete the ${window}-session window yet.`;
    return [
      {
        key: "closure",
        label: "Holiday",
        width: 148,
        render: (r) => (
          <Typography component="span" sx={{ fontWeight: 600, whiteSpace: "nowrap" }}>
            {name(r)}
            {isAhead(r) && (
              <Typography
                component="span"
                color="text.secondary"
                sx={{ fontSize: "0.7rem", fontWeight: 400, ml: 0.5 }}
              >
                ahead
              </Typography>
            )}
            {r.blocks > 1 && (
              <Typography
                component="span"
                color="text.secondary"
                sx={{ fontSize: "0.7rem", fontWeight: 400, ml: 0.5 }}
              >
                bridged · {r.blocks} holidays
              </Typography>
            )}
          </Typography>
        ),
        filter: { type: "ticks", value: name },
        info: "The festival of the closure. A bridged long holiday (two holidays joined by leave days) is one row, printed as its first → last festival; 'ahead' marks a holiday the data has not reached yet.",
      },
      {
        key: "dates",
        label: "Closed",
        width: 168,
        render: (r) => fmtDateRange(r.start_date, r.end_date),
        filter: { type: "date", value: (r) => r.start_date },
        info: "The closure's first → last calendar day.",
      },
      {
        key: "kind",
        label: "Class",
        width: 84,
        render: (r) => HOLIDAY_KIND_LABEL[r.kind],
        filter: { type: "ticks", value: (r) => HOLIDAY_KIND_LABEL[r.kind] },
      },
      {
        key: "closed",
        label: "Sessions",
        align: "right",
        width: 58,
        render: (r) => fmtSessions(r.closed_sessions),
        filter: { type: "range", value: (r) => r.closed_sessions },
        info: "A-share sessions the closure skips.",
      },
      // ---- the window before the eve ----
      {
        key: "pre5",
        label: "Return",
        group: `${window} sessions before`,
        align: "right",
        width: 82,
        render: (r) => <Signed v={r.pre5_ret} partial={incomplete(r.n_pre)} />,
        filter: { type: "range", value: (r) => r.pre5_ret },
        info: `Sum of the cross-sectional median return over the ${window} sessions before the eve. ${windowNote}`,
      },
      {
        key: "eve",
        label: "Eve",
        group: `${window} sessions before`,
        align: "right",
        width: 82,
        render: (r) => <Signed v={r.eve_ret} />,
        filter: { type: "range", value: (r) => r.eve_ret },
        info: "The eve's own cross-sectional median return.",
      },
      {
        key: "pre_down",
        label: "Codes down",
        group: `${window} sessions before`,
        align: "right",
        width: 82,
        render: (r) => (
          <Signed v={r.pre_down} format={(v) => fmtShare(v, 1)} partial={incomplete(r.n_pre)} />
        ),
        filter: { type: "range", value: (r) => r.pre_down },
        info: "Average share of the scope's codes that fell, over the window.",
      },
      {
        key: "pre_amt",
        label: "Turnover gap",
        group: `${window} sessions before`,
        align: "right",
        width: 82,
        render: (r) => (
          <Signed v={r.pre_amt} format={(v) => fmtGapPct(v)} partial={incomplete(r.n_pre)} />
        ),
        filter: { type: "range", value: (r) => r.pre_amt },
        info: "Average gap of the scope's total turnover to its prior-20-session mean (negative = thinner).",
      },
      // ---- the window after the first session back ----
      {
        key: "post1",
        label: "First day",
        group: `${window} sessions after`,
        align: "right",
        width: 82,
        render: (r) => <Signed v={r.post1_ret} />,
        filter: { type: "range", value: (r) => r.post1_ret },
        info: "The first session back's own cross-sectional median return.",
      },
      {
        key: "post5",
        label: "Return",
        group: `${window} sessions after`,
        align: "right",
        width: 82,
        render: (r) => <Signed v={r.post5_ret} partial={incomplete(r.n_post)} />,
        filter: { type: "range", value: (r) => r.post5_ret },
        info: `Sum of the cross-sectional median return over the ${window} sessions after the closure. ${windowNote}`,
      },
      {
        key: "post_down",
        label: "Codes down",
        group: `${window} sessions after`,
        align: "right",
        width: 82,
        render: (r) => (
          <Signed v={r.post_down} format={(v) => fmtShare(v, 1)} partial={incomplete(r.n_post)} />
        ),
        filter: { type: "range", value: (r) => r.post_down },
        info: "Average share of the scope's codes that fell, over the window.",
      },
      {
        key: "post_amt",
        label: "Turnover gap",
        group: `${window} sessions after`,
        align: "right",
        width: 82,
        render: (r) => (
          <Signed v={r.post_amt} format={(v) => fmtGapPct(v)} partial={incomplete(r.n_post)} />
        ),
        filter: { type: "range", value: (r) => r.post_amt },
        info: "Average gap of the scope's total turnover to its prior-20-session mean (positive = heavier).",
      },
    ];
  }, [window]);

  return (
    <ExpandedTable<HolidayEventRow>
      columns={columns}
      rows={events as HolidayEventRow[]}
      rowKey={(r) => r.start_date}
      enableFilters
      paginated
      defaultRowsPerPage={25}
      rowsPerPageOptions={[15, 25, 52]}
      maxHeight={560}
      cellPx={0.75}
      selectedRowKey={selectedStart}
      onRowClick={(r) => onSelect(selectedStart === r.start_date ? null : r.start_date)}
      filterScopeDeps={filterScopeDeps}
      emptyState={
        <Typography color="text.secondary" sx={{ p: 2 }}>
          No public-holiday events for this slice.
        </Typography>
      }
    />
  );
}
