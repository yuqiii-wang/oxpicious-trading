/**
 * PortfolioSignalHistoryPanel — the PORTFOLIO tier's HISTORY surface
 * (analysis_signals.portfolio_history_signals, the 2026-10-21 event
 * tier; the SignalHistoryPanel's portfolio sibling): ONE ROW PER
 * PORTFOLIO SIGNAL — the coordinated composite event at its own event
 * date (the day the coordination completed), the row carrying the
 * event's identity (the orchestrating family's word + the coordinated
 * sub rule). Expanding a row renders THAT event's
 * coordinated CELL SIGNALS under it (2026-10-23, user-directed: the
 * cell signals sit under their RESPECTIVE portfolio signal, never
 * merged across a day's events) — the member records at their OWN
 * days under the member-action invariant: at least TWO actions on at
 * least TWO codes per event, different dates allowed. A member is a
 * record the TRIGGERED PORTFOLIO SIGNAL sets itself (the simplified
 * 2026-10-24 design: no sourcing from the standalone families' tiers)
 * — the hedge family's per-curve WITNESS records (each curve's
 * deepest-alive RSI-tail breach run start, on its OWN day); a legacy
 * row may still resolve a sourced cell event through cell_signals
 * (the documented fallback kind).
 *
 * Rendered on the SHARED ExpandedTable with the per-column header
 * filters (the Date range + the regime ticks, the per-code panel's
 * set), newest first — the server order.
 */
import { useCallback, useMemo, type ReactNode } from "react";
import {
  Box,
  Chip,
  Paper,
  Tooltip,
  Typography,
} from "@mui/material";
import { useDocs } from "@/shared/docs";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import { SignalRecordsTable } from "@/shared/components/signal-code-trend";
import {
  SIGNAL_TYPE_LABELS,
  signalRecordName,
  signalSubWord,
} from "@/shared/components/signal-code-trend/families";
import { tickDotItem } from "@/shared/components/signal-code-trend/tickDotItem";
import { regimeAccentColor } from "@/shared/charts/regimeBands";
import { fmtDate } from "@/shared/datetime";
import type {
  PortfolioEventMemberSignal,
  PortfolioHistorySignal,
} from "@/lib/api-client";

import {
  portfolioEventRowKey,
  portfolioMemberToRecord as toRecord,
  portfolioTypeLabel,
  subEventClass,
} from "./common";

export interface PortfolioSignalHistoryPanelProps {
  /** The portfolio's coordinated SIGNAL events (the composite/
   *  pair-native rule cells' replayed triggers, each with its member
   *  cell-level signals), newest first — already sub-type-filtered by
   *  the host. */
  events: PortfolioHistorySignal[];
  /** The currently expanded event row key (one at a time), or null. */
  expandedRow: string | null;
  /** Row click — set or clear the expansion. */
  onExpandedRowChange: (key: string | null) => void;
  /** Optional caller-supplied block rendered inside the panel above
   *  the caption. */
  headerExtra?: ReactNode;
  /** Optional display name for a member's code (the page's own
   *  vocabulary — the hedge-pairs page names its debt yield legs
   *  "城投债 AAA · 5Y"); undefined = the raw code / the default word. */
  codeLabel?: (code: string) => string | undefined;
}

/** One rendered row = ONE PORTFOLIO SIGNAL (a coordinated composite
 *  event) with its OWN member cell signals — the coordinated cells
 *  sit under their respective portfolio signal. */
export interface PortfolioEventRow {
  key: string;
  event: PortfolioHistorySignal;
  members: PortfolioEventMemberSignal[];
}

/** The member records' fixed display order (the members fired on their
 *  own days — oldest witness first tells the coordination's story). */
const ACTION_ORDER = ["buy", "sell", "wait"];

/** A yield leg's code ('cgb_10y', 'mtn_aaa_3y', 'ncd_aaa_1y') as a
 *  caption word — "CGB 10Y", "MTN AAA 3Y" (the curve key, a space, the
 *  tenor token); the fallback when the host names no label. */
function yieldLegWord(code: string): string {
  const i = code.lastIndexOf("_");
  return i > 0
    ? `${code.slice(0, i)} ${code.slice(i + 1)}`.toUpperCase()
    : code.toUpperCase();
}

/** A DEBT-mode witness's event-day context as one caption phrase (the
 *  hedge_pairs DEBT mode, 2026-11-29; "" on every other member): the
 *  index witness's premium reading; the yield witness's trend reading
 *  (its yield-level z against the trailing 20-row mean, the rally bar it
 *  cleared and the margin — or the z as context on the loosest at-least
 *  rung) + the regime readings the 2026-11-30 yield-level refactor added
 *  (the yield's bp above its trailing-year low with the cell's veto rung,
 *  the pair's see-saw correlation) + the yield level of ITS leg; on the
 *  hp_debt_yield_high turn the yield witness's level turn (the HIGH
 *  streak it closed, its bp below the year high) and the index witness's
 *  own tail state. Any ChinaBond curve x tenor — the member's own code,
 *  named through the host's label or the default word. */
function memberContextText(
  c: PortfolioEventMemberSignal["context"],
  legName: string,
): string {
  if (!c) return "";
  const parts: string[] = [];
  const erp = c.erp_context;
  if (erp) {
    const z = erp.z_756 != null ? `z ${erp.z_756 >= 0 ? "+" : ""}${erp.z_756.toFixed(2)}` : "";
    const pct = erp.pct_rank != null ? `pct ${(erp.pct_rank * 100).toFixed(0)}%` : "";
    parts.push(["ERP", `${erp.erp.toFixed(2)}`, z, pct].filter(Boolean).join(" "));
  }
  const signed = (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}`;
  if (c.yield_state === "yield_leaves_year_high") {
    // the hp_debt_yield_high turn — the yield leg's LEVEL witness
    parts.push([
      "yield left its year-high band",
      c.high_streak_run != null ? `after ${c.high_streak_run} rows` : "",
    ].filter(Boolean).join(" "));
    if (c.yield_dhi_bp != null) {
      parts.push(`${c.yield_dhi_bp.toFixed(1)}bp below year high`);
    }
  } else if (c.yield_z != null) {
    if (c.rally_required === false) {
      parts.push(
        `yield z ${c.yield_z.toFixed(2)}σ vs 20-row mean (context — rally not required)`,
      );
    } else {
      const bar = c.yield_z_bar != null ? `bar ${c.yield_z_bar.toFixed(1)}σ` : "";
      const margin = c.rally_margin_z != null ? `margin ${c.rally_margin_z.toFixed(2)}σ` : "";
      parts.push([
        "yield rallying",
        `z ${c.yield_z.toFixed(2)}σ vs 20-row mean`,
        bar,
        margin,
      ].filter(Boolean).join(" · "));
    }
    if (c.yield_dlo_bp != null) {
      parts.push(
        `${c.yield_dlo_bp.toFixed(1)}bp above year low${
          c.level_low_bp != null ? ` (veto > ${c.level_low_bp}bp)` : ""}`,
      );
    }
  }
  if (c.index_washed != null) {
    parts.push(c.index_washed
      ? "index in its tail — joins the buy"
      : "index not washed — the bond leads");
  }
  if (c.bond_stance != null) {
    // the bond leg's stance by the yield's range position (the level
    // re-think, 2026-11-30: low yield → sell, not buy)
    const at = c.yield_range_pos != null
      ? ` (yield at ${(c.yield_range_pos * 100).toFixed(0)}% of its year's range)`
      : "";
    parts.push(c.bond_stance === "sell"
      ? `bond SELL — not held${at}`
      : `bond held as the hedge${at}`);
  }
  if (c.seesaw_corr != null) {
    parts.push(`see-saw ${signed(c.seesaw_corr)} (${c.seesaw_window ?? 120}-row corr)`);
  }
  if (c.yield_pct != null) parts.push(`${legName} ${c.yield_pct.toFixed(2)}%`);
  return parts.join(" · ");
}

/** The expanded row's content — THIS portfolio signal's coordinated
 *  CELL SIGNALS through the shared records table (the sourced
 *  component cells' own records and the legs' witnesses on their OWN
 *  days, plus the pair response legs on the event day). Module scope
 *  (pure over the row): stays identity-stable for the memoized shared
 *  table. */
function eventCellRecords(row: PortfolioEventRow): ReactNode {
  const e = row.event;
  return (
    <Box sx={{ p: 1 }}>
      {row.members.length > 0 ? (
        <SignalRecordsTable
          caption={
            `Coordinated cell signals under ${signalRecordName(
              e.signal_type, e.signal_sub_type)}`
          }
          rows={row.members.map(toRecord)}
          showDate
          showCode
          splitSignal
        />
      ) : (
        <Typography variant="caption" color="text.secondary" sx={{ px: 0.5 }}>
          No cell signals recorded for this portfolio signal.
        </Typography>
      )}
    </Box>
  );
}

/** The regime ticks menu's accent-dot renderer (module scope — pure
 *  over the label, no theme read). */
const regimeDot = tickDotItem((v) => regimeAccentColor(v));

export default function PortfolioSignalHistoryPanel({
  events,
  expandedRow,
  onExpandedRowChange,
  headerExtra,
  codeLabel,
}: PortfolioSignalHistoryPanelProps) {
  // One row per PORTFOLIO SIGNAL, the server order (newest first);
  // each row carries ITS OWN member cell signals — never merged across
  // the day's other events.
  const rows = useMemo<PortfolioEventRow[]>(() => {
    return events.map((e) => {
      const members = [...e.members].sort((a, b) =>
        a.date.localeCompare(b.date)
          || ACTION_ORDER.indexOf(a.action) - ACTION_ORDER.indexOf(b.action));
      return { key: portfolioEventRowKey(e), event: e, members };
    });
  }, [events]);

  const handleRowClick = useCallback(
    (row: PortfolioEventRow) => {
      onExpandedRowChange(expandedRow === row.key ? null : row.key);
    },
    [expandedRow, onExpandedRowChange],
  );

  const docs = useDocs();
  const columns = useMemo<ExpandedTableColumn<PortfolioEventRow>[]>(() => {
    return [
      {
        key: "date",
        label: "Date",
        render: (row) => fmtDate(row.event.date),
        filter: { type: "date", value: (row) => row.event.date },
      },
      {
        key: "portfolio_type",
        label: "Portfolio signal type",
        info: docs.text("ui.portfolio-history.col.type"),
        render: (row) =>
          SIGNAL_TYPE_LABELS[row.event.signal_type] ??
          row.event.signal_type,
      },
      {
        key: "portfolio_sub_type",
        label: "Portfolio signal sub type",
        align: "center",
        info: docs.text("ui.portfolio-history.col.sub-type"),
        render: (row) => {
          const e = row.event;
          return (
            <Tooltip
              title={
                `${e.signal_sub_type} — ` +
                `${portfolioTypeLabel(e.portfolio_type)} · ` +
                `${subEventClass(e.signal_sub_type) ?? "event"}`
              }
              arrow
            >
              <Chip
                size="small"
                variant="outlined"
                label={signalSubWord(e.signal_type, e.signal_sub_type)}
                sx={{ fontSize: "0.65rem", height: 20, maxWidth: 220 }}
              />
            </Tooltip>
          );
        },
      },
      {
        key: "members",
        label: "Cell signals",
        align: "right",
        info: docs.text("ui.portfolio-history.col.members"),
        render: (row) => (
          <Tooltip
            title={
              <Box sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
                {row.members.map((m) => {
                  // the member's display code + the yield leg's caption
                  // word: the host's vocabulary when it names one
                  const name = codeLabel?.(m.code);
                  const context = memberContextText(
                    m.context, name ?? yieldLegWord(m.code));
                  return (
                    <Typography key={`${m.code}-${m.signal_sub_type}-${m.date}`}
                      variant="caption"
                      // WRAPS (2026-11-30): the debt witnesses' captions
                      // carry the level + see-saw readings since the
                      // yield-level refactor — three clauses longer than the
                      // premium-only line, and a single no-wrap line ran
                      // off the viewport's right edge under this
                      // right-aligned column
                      sx={{
                        display: "block",
                        whiteSpace: "normal",
                        maxWidth: 520,
                        lineHeight: 1.5,
                      }}
                    >
                      {signalRecordName(m.signal_type, m.signal_sub_type)}
                      {" — "}{name ?? m.code}{" · "}{m.action.toUpperCase()}
                      {" @ "}{fmtDate(m.date)}
                      {context && ` · ${context}`}
                    </Typography>
                  );
                })}
                {row.members.length === 0 && (
                  <Typography variant="caption" sx={{ display: "block" }}>
                    no cell signals recorded
                  </Typography>
                )}
              </Box>
            }
            arrow
          >
            <Chip
              size="small"
              variant="outlined"
              label={`${row.members.length} cell signal${
                row.members.length === 1 ? "" : "s"
              }`}
              sx={{ fontSize: "0.65rem", height: 18 }}
            />
          </Tooltip>
        ),
      },
      {
        key: "confidence",
        label: "Confidence",
        align: "right",
        info: docs.text("ui.portfolio-history.col.confidence"),
        render: (row) => `${row.event.confidence_pct.toFixed(2)}%`,
      },
      {
        key: "regime",
        label: "regime",
        align: "center",
        info: docs.text("ui.portfolio-history.col.regime"),
        filter: {
          type: "ticks",
          value: (row) => row.event.regime_state,
          renderItem: regimeDot,
        },
        render: (row) => (
          <Box
            component="span"
            sx={{
              color:
                regimeAccentColor(row.event.regime_state) ?? "text.disabled",
              fontWeight: 600,
            }}
          >
            {row.event.regime_state === "calm"
              ? "·"
              : row.event.regime_state === "all"
                ? "pool"
                : row.event.regime_state}
          </Box>
        ),
      },
    ];
  }, [docs, codeLabel]);

  return (
    <Paper variant="outlined" sx={{ p: 1.25 }}>
      {headerExtra}
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ display: "block", mb: 0.75, px: 0.5 }}
      >
        Portfolio history signals · {rows.length} coordinated portfolio
        {" "}signal{rows.length === 1 ? "s" : ""} — click a row to expand
        its cell signals
      </Typography>
      <ExpandedTable
        columns={columns}
        rows={rows}
        rowKey={(row) => row.key}
        maxHeight={300}
        enableFilters
        filterScopeDeps={[events]}
        onRowClick={handleRowClick}
        selectedRowKey={expandedRow}
        expandedRowKey={expandedRow}
        expandedContent={eventCellRecords}
        emptyState={
          <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
            No recorded portfolio signals for this pair.
          </Typography>
        }
      />
    </Paper>
  );
}
