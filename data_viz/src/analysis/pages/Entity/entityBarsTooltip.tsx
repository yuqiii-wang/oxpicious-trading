/**
 * entityBarsTooltip — the axis tooltip of the Entity page's composition
 * bars for ONE bucket (a report date, or the quarter its reports fall in).
 * Renders React elements via renderReactElement + tooltipComponents (the
 * repo's tooltip convention — no ad-hoc HTML).
 *
 * Report dates are staggered across sources, so a bucket usually carries
 * only part of an entity's securities: the tooltip therefore lists ONLY
 * the positions in that bucket — one row each — and folds the rest of the
 * chart's series into a single line ("N of the top 10 series are not in
 * this bucket"). A security absent from the bucket is never shown with a
 * carried-over value.
 *
 * Sections, in order:
 *   bucket header — the bucket key, how many positions it carries and
 *     their Σ in the active measure; a quarter adds the report dates
 *     folded into it
 *   float-list note — when any position in the bucket is float-list only:
 *     a warning when the report is stored with NO full list (a data gap),
 *     a plain line when the stored full list just does not rank the holder
 *   one row per listed position — its measure in that bucket (bold), the
 *     OTHER measure muted after it, then the report's own holding ratio
 *     ("42.62% stake") and, where a list prints the holder twice, the
 *     number of printed rows behind the summed position
 *   the fold — "Others (n)" and its Σ, when any folded security is in the
 *     bucket (no stake: a sum of ratios across securities means nothing)
 *   the absent-series line
 *   unpriced note — Value measure only: the positions with no close at the
 *     report date, which the bar leaves out
 *   the tick hint
 */
import React from "react";
import {
  escapeTooltipText,
  renderReactElement,
  tooltipComponents,
} from "@/lib/react-tooltip-renderer";
import { fmtNum } from "@/lib/series";
import { fmtDate } from "@/shared/datetime";
import {
  bucketTotal,
  fmtMeasure,
  OTHERS_SERIES,
  measureOf,
  type EntityBucket,
  type EntityGranularity,
  type EntityMeasure,
} from "./entityModel";

export interface EntityBarsTooltipArgs {
  buckets: EntityBucket[];
  measure: EntityMeasure;
  /** The page's granularity — a quarter header lists its folded dates. */
  granularity: EntityGranularity;
  /** Codes with a series of their own, in series order. */
  listed: string[];
  /** The codes folded into "Others". */
  others: string[];
  labelByCode: Record<string, string>;
  colorByCode: Record<string, string>;
  othersColor: string;
  /** Position rows the tooltip shows at most. */
  maxRows: number;
}

/** One tooltip row: its sort key (the value it shows) and its nodes. */
interface TooltipRow {
  value: number | null;
  nodes: React.ReactNode[];
}

export function buildEntityBarsTooltip(args: EntityBarsTooltipArgs) {
  const { buckets, measure, granularity, listed, others, labelByCode, colorByCode, othersColor, maxRows } = args;

  const muted = (text: string) =>
    React.createElement("span", { style: { opacity: 0.55 } }, text);
  const dot = (color: string) =>
    React.createElement("span", { style: { color } }, "●");
  // Node lists are always SPREAD into createElement, never passed as one
  // array child: React's dev build validates array children for keys at
  // createElement time and logs a warning per array (console noise).
  const row = (nodes: React.ReactNode[]) =>
    React.createElement(tooltipComponents.Row, null, ...nodes);

  /** A position's row in the bucket — the measure bold, the rest muted;
   *  null when the holder is not on that report's list. */
  const positionRow = (d: EntityBucket, code: string): TooltipRow | null => {
    if (!d.quantity.has(code)) return null;
    const count = d.quantity.get(code) ?? null;
    const value = d.value.get(code) ?? null;
    // the React renderer does not escape text — names may carry & / <
    const nodes: React.ReactNode[] = [
      dot(colorByCode[code] ?? ""),
      ` ${escapeTooltipText(labelByCode[code] ?? code)} `,
    ];
    if (measure === "quantity") {
      nodes.push(
        React.createElement(tooltipComponents.Bold, null, fmtMeasure(count, "quantity")),
        muted(value == null ? " · unpriced" : ` · ${fmtMeasure(value, "value")}`),
      );
    } else {
      nodes.push(
        React.createElement(tooltipComponents.Bold, null, fmtMeasure(value, "value")),
        muted(count == null ? " · no count" : ` · ${fmtMeasure(count, "quantity")}`),
      );
    }
    const stake = d.stake.get(code);
    if (stake != null) nodes.push(muted(` · ${fmtNum(stake, 2)}% stake`));
    const nRows = d.nRows.get(code);
    if (nRows != null) nodes.push(muted(` · ${nRows} printed rows`));
    return { value: measureOf(d, code, measure), nodes };
  };

  return {
    trigger: "axis" as const,
    formatter: (params: unknown) => {
      const list = (Array.isArray(params) ? params : [params]) as Array<{ dataIndex?: number }>;
      const idx = list[0]?.dataIndex ?? 0;
      const d = buckets[idx];
      if (!d) return "";

      const children: React.ReactNode[] = [
        React.createElement(
          tooltipComponents.Header,
          null,
          `${d.key} · ${d.nHeld} position${d.nHeld === 1 ? "" : "s"} · Σ ${fmtMeasure(bucketTotal(d, measure), measure)}`,
        ),
        React.createElement(
          "div",
          { style: { opacity: 0.8, marginBottom: 4 } },
          measure === "value"
            ? "value = quantity × the close at the report date"
            : "quantity = shares / units held",
        ),
      ];
      // a quarter header lists the report dates folded into it
      if (granularity === "quarter" && d.reportDates.length > 1) {
        children.push(
          React.createElement(
            "div",
            { style: { opacity: 0.7, marginBottom: 4 } },
            `reports: ${d.reportDates.map((rd) => fmtDate(rd)).join(", ")}`,
          ),
        );
      }

      // Float-list positions — the report names the holder on its float
      // list only. The gap first (a report stored with no full list), then
      // the plain case; both lines when the date carries both.
      const nPlain = d.nFloat - d.nNoFull;
      if (d.nNoFull > 0) {
        children.push(
          React.createElement(
            "div",
            { style: { marginTop: 2, marginBottom: 4 } },
            React.createElement(
              "span",
              { style: { fontWeight: 600 } },
              `⚠ ${d.nNoFull} of ${d.nHeld} positions ${d.nNoFull === 1 ? "sits" : "sit"} on a report stored with no full list`,
            ),
            " — only its float list reached the data: no stake is printed, holders whose shares are all restricted are absent, and an arrival / exit here may be a data gap, not a trade",
          ),
        );
      }
      if (nPlain > 0) {
        children.push(
          React.createElement(
            "div",
            { style: { opacity: 0.75, marginTop: 2, marginBottom: 4 } },
            `${nPlain} of ${d.nHeld} positions ${nPlain === 1 ? "is" : "are"} float-list only — not ranked on the report's full top-10 list; the count is the unrestricted shares, and no stake is printed`,
          ),
        );
      }

      const rows: TooltipRow[] = [];
      let absent = 0;
      for (const code of listed) {
        const row = positionRow(d, code);
        if (row) rows.push(row);
        else absent += 1;
      }

      // the fold shows only when a folded security is on the date. No stake
      // on this row: a sum of ratios across different securities is not a
      // number that means anything.
      const othersOnDate = others.filter((code) => d.quantity.has(code));
      if (othersOnDate.length > 0) {
        let sum: number | null = null;
        for (const code of othersOnDate) {
          const v = measureOf(d, code, measure);
          if (v != null) sum = (sum ?? 0) + v;
        }
        rows.push({
          value: sum,
          nodes: [
            dot(othersColor),
            ` ${OTHERS_SERIES} (${othersOnDate.length}) `,
            React.createElement(tooltipComponents.Bold, null, fmtMeasure(sum, measure)),
          ],
        });
      }

      // by the value each row shows; what cannot be measured sinks to the bottom
      rows.sort((a, b) => (b.value ?? -1) - (a.value ?? -1));
      for (const r of rows.slice(0, maxRows)) children.push(row(r.nodes));
      if (rows.length > maxRows) {
        children.push(
          React.createElement("div", { style: { opacity: 0.7, marginTop: 2 } }, `… +${rows.length - maxRows} more`),
        );
      }
      if (absent > 0) {
        children.push(
          React.createElement(
            "div",
            { style: { opacity: 0.6, marginTop: 2 } },
            `${absent} of the top ${listed.length} series ${absent === 1 ? "is" : "are"} not in this bucket`,
          ),
        );
      }

      // Value measure only: the positions the bar leaves out for want of a
      // close at the report date — said plainly, with the size they WOULD
      // carry (their count), so the bar is never read as the whole holding.
      if (measure === "value" && d.nPriced < d.nHeld) {
        let unpricedCount: number | null = null;
        for (const [code, count] of d.quantity) {
          if (d.value.get(code) == null && count != null) {
            unpricedCount = (unpricedCount ?? 0) + count;
          }
        }
        children.push(
          React.createElement(
            "div",
            { style: { marginTop: 4 } },
            React.createElement(
              "span",
              { style: { fontWeight: 600 } },
              `⚠ ${d.nHeld - d.nPriced} of ${d.nHeld} positions are NOT in the bar`,
            ),
            " — no close at the report date (or no count)",
            unpricedCount == null ? "" : `; they hold ${fmtMeasure(unpricedCount, "quantity")} shares / units`,
          ),
        );
      }

      children.push(
        React.createElement(
          "div",
          { style: { opacity: 0.6, marginTop: 4 } },
          "Click the bar to expand it — 1 tick = that bar's positions · 2+ ticks = compare",
        ),
      );
      return renderReactElement(React.createElement(React.Fragment, null, ...children));
    },
  };
}
