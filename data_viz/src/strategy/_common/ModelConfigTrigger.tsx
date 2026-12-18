/**
 * ModelConfigTrigger — the model-config TRIGGER of one trade decision,
 * imported EXACTLY from the displayed run's config (user-directed
 * 2026-12-17: "implement on-traded day config trigger importing the
 * exact config trigger to tooltip, not to custom by rows") and composed
 * from the shared tooltip-house kit (same-day: "refactor the tooltip to
 * as complex that can house multiple tables same UI style as model
 * config trigger, also update for trend signal hover as well") — one
 * SECTION among the tooltip's tables, the house line style throughout.
 * The block reads the run's stored kernel params (`parseKernel` + the
 * stored `conf_threshold`) and renders the trigger the way the config
 * defines it —
 *
 *   BUY #108
 *   MODEL CONFIG TRIGGER
 *   gate ≥ 5: macd×1 +0.0 · open_close_gap×0.75 +94.0 → +40.3
 *   history: t-7:count[b 86.4 ×2] … → +21.6 · amplify ×2
 *   continuous: valuation.pe_ratio×2 +0.00→tilt +0.00 · ×1.00
 *
 * each gate dim carrying its EXACT config weight (the trained 0/0.25 /
 * … / 2 step, never a derived share; a dim the config weighted 0 is not
 * part of the trigger and stays out; an empty gate map is the neutral
 * kernel — every family ×1), the verdict line the config's own
 * threshold, and the history / continuous lines the exact cell / dim
 * weights the blend read (the reason's `pot` / `continuous` evidence
 * carries them verbatim). A binary decision (no __MIX__ payload —
 * oracle, LAST DAY SELL) has no kernel in play: its own reason rows are
 * the trigger.
 *
 * OhlcVRows — the day's OHLCV table (O / H / L / C + Amount 亿 — the
 * repo's volume convention) as its own house section, for the tooltip
 * surfaces with no other OHLC display (the DecisionTable's Reason
 * cells). The code-trend tooltip runs `ohlcVOnly` (its O/H/L/C + Amount
 * rows ARE the OHLCV, titled there) and must not duplicate them.
 *
 * Plain host elements + inline styles only — the SAME node rides an
 * ECharts html tooltip (renderReactElement handles function components
 * and inline styles) and an MUI Tooltip title alike. The `escapeText`
 * prop marks the ECharts surface: its renderer inserts strings into an
 * HTML string, so reason-derived text must be entity-escaped there
 * (React text nodes in the MUI surface stay raw).
 */
import React from "react";
import type { ReactNode } from "react";
import { escapeTooltipText } from "@/lib/react-tooltip-renderer";
import { fmtNum } from "@/lib/series";
import {
  TooltipCells,
  TooltipLine,
  TooltipSectionTitle,
} from "@/shared/charts/tooltipSections";
import { DOWN_COLOR, UP_COLOR } from "@/theme/chart-palette";
import type { StrategyDecision, StrategyOhlcRow } from "@shared/types";
import {
  fmtDimWeight,
  groupHistoryReadings,
  parseMixReason,
  splitReasonRows,
  type ExactKernelConfig,
} from "./mixReason";

/** The LAST DAY SELL purple — the final-liquidation accent (a per-file
 *  constant on every surface that draws the row; not a palette token). */
const LAST_DAY_SELL_COLOR = "#9575cd";

const isLastDaySell = (d: { side: string; signal_reason: string }): boolean =>
  d.side === "SELL" && !!d.signal_reason?.startsWith("LAST DAY SELL");

/** One-decimal signed magnitude — the collector's `{:+.1f}` human-tail
 *  format (the gate signal's `+92.0` look). */
function signed1(v: number): string {
  return (v >= 0 ? "+" : "") + v.toFixed(1);
}

/** Two-decimal signed magnitude — the continuous dims' readings / tilts. */
function signed2(v: number): string {
  return (v >= 0 ? "+" : "") + v.toFixed(2);
}

/** The house's size hierarchy inside the trigger section (user-directed
 *  2026-12-17: "kernel name and parent headers of diff font sizes"): the
 *  parent header and the kernel (line) names sit at 12 over the kit's
 *  11 body. */
const HEADER_FONT = 12;

/** A confidence VALUE — NON-ZERO carries its sign color (green / red)
 *  and weight; zero reads muted (user-directed: "none zero confidence
 *  to as diff color"). */
function confSpan(v: number | null, key: string, digits = 1): ReactNode {
  if (v === null) {
    return React.createElement(
      "span",
      { key, style: { color: "#9e9e9e" } },
      "no reading",
    );
  }
  const on = v !== 0;
  return React.createElement(
    "span",
    {
      key,
      style: {
        color: on ? (v > 0 ? UP_COLOR : DOWN_COLOR) : "#9e9e9e",
        fontWeight: on ? 600 : undefined,
      },
    },
    digits === 1 ? signed1(v) : signed2(v),
  );
}

/** A BOLD item NAME (the gate dim / history cell / continuous dim). */
function nameSpan(key: string, text: string): ReactNode {
  return React.createElement(
    "span",
    { key, style: { fontWeight: 700 } },
    text,
  );
}

/** The model-config trigger of one decision — the tooltip's trigger
 *  SECTION (after the day's OHLCV table where that exists). COMPACT
 *  (user-directed 2026-12-17: "summarize and compress to compact …
 *  better formatting"): the history keeps only the cells that actually
 *  READ something (all-zero cells are summary-dropped, capped at 8 with
 *  a +N tail), the gate keeps the config's weighted dims, and the
 *  values color by sign — zero muted. */
export function ModelConfigTrigger({
  decision,
  kernel,
  escapeText = false,
}: {
  decision: Pick<StrategyDecision, "side" | "decision_no" | "signal_reason">;
  /** The displayed run's exact config (exactKernelOf) — the gate dims'
   *  weights and the verdict threshold. null = no kernel block (the
   *  neutral gate: every family ×1). */
  kernel?: ExactKernelConfig | null;
  /** True on the ECharts html-tooltip surface (strings reach an HTML
   *  string — escape reason-derived text); default false (React). */
  escapeText?: boolean;
}): ReactNode {
  const { mix, human } = parseMixReason(decision.signal_reason);
  const esc = (s: string) => (escapeText ? escapeTooltipText(s) : s);
  const color = decision.side === "BUY"
    ? UP_COLOR
    : isLastDaySell(decision)
      ? LAST_DAY_SELL_COLOR
      : DOWN_COLOR;
  const lines: ReactNode[] = [
    // The action header — what the config triggered (parent-header size).
    React.createElement(TooltipLine, {
      key: "hdr",
      children: React.createElement(
        "span",
        { style: { color, fontWeight: 700, fontSize: HEADER_FONT } },
        `${decision.side} #${decision.decision_no}`,
      ),
    }),
    React.createElement(TooltipSectionTitle, {
      key: "title",
      size: HEADER_FONT,
      children: "Model config trigger",
    }),
  ];

  if (mix) {
    const gateMap = kernel?.gate ?? {};
    // An EMPTY gate map is the neutral kernel — every family ×1. A
    // trained map names its dims; a dim it does not name weighs 0 and
    // is not part of the trigger.
    const neutral = Object.keys(gateMap).length === 0;
    const weightOf = (dim: string): number =>
      neutral ? 1 : gateMap[dim] ?? 0;
    const threshold = kernel?.confThreshold ?? null;

    // gate ≥ threshold: dim×weight signal … → gate — the config's own
    // trigger expression on the day's signals; each confidence colored
    // by sign (zero muted).
    const dims = mix.algos
      .map((a) => ({ a, w: weightOf(a.algo) }))
      .filter(({ w }) => w > 1e-9);
    const gateChildren: ReactNode[] = [];
    dims.forEach(({ a, w }, i) => {
      if (i > 0) gateChildren.push(" · ");
      gateChildren.push(nameSpan(`n${i}`, esc(a.a)));
      gateChildren.push(` ×${fmtDimWeight(w)} `);
      gateChildren.push(confSpan(a.c, `c${i}`));
    });
    lines.push(
      React.createElement(TooltipLine, {
        key: "gate",
        label: `gate${threshold != null ? ` ≥ ${fmtNum(threshold, 2)}` : ""}  `,
        labelSize: HEADER_FONT,
        children: [
          ...gateChildren,
          " → ",
          React.createElement(
            "span",
            { key: "g", style: { fontWeight: 700, color: mix.blended >= 0 ? UP_COLOR : DOWN_COLOR } },
            signed1(mix.blended),
          ),
        ],
      }),
    );

    const k = mix.kernel;
    if (k) {
      const amp =
        k.state === "amplify" || k.state === "nullify"
          ? ` ×${fmtDimWeight(k.amplify)}`
          : "";
      // history: COMPACT — only the cells that actually READ something
      // (an all-zero lag day says nothing), capped at 8 with a +N tail;
      // the cell name bold, the readings colored by sign. The exact
      // cell weights ride each side (×w).
      const groups = groupHistoryReadings(k.pot);
      if (groups.length > 0) {
        const live = groups
          .flatMap((g) => g.readings)
          .filter((r) => (r.buy ?? 0) !== 0 || (r.sell ?? 0) !== 0);
        const CAP = 8;
        const shown = live.slice(0, CAP);
        const histChildren: ReactNode[] = [];
        shown.forEach((r, i) => {
          if (i > 0) histChildren.push(" · ");
          const name = r.desc === "total" ? `t-${r.lag}` : `t-${r.lag}:${r.desc}`;
          const sides: ReactNode[] = [];
          // COMPACT: a side reads only when its reading is non-zero — a
          // weighted-but-zero side says nothing and stays out.
          if (r.buyWeight > 1e-9 && (r.buy ?? 0) !== 0) {
            sides.push(React.createElement(
              "span",
              { key: `b${i}` },
              "b ",
              confSpan(r.buy, `bv${i}`),
              ` ×${fmtDimWeight(r.buyWeight)}`,
            ));
          }
          if (r.sellWeight > 1e-9 && (r.sell ?? 0) !== 0) {
            if (sides.length > 0) sides.push(" · ");
            sides.push(React.createElement(
              "span",
              { key: `s${i}` },
              "s ",
              confSpan(r.sell, `sv${i}`),
              ` ×${fmtDimWeight(r.sellWeight)}`,
            ));
          }
          histChildren.push(nameSpan(`hn${i}`, esc(name)));
          if (sides.length > 0) {
            histChildren.push("[");
            histChildren.push(...sides);
            histChildren.push("]");
          }
        });
        if (live.length > CAP) {
          histChildren.push(` +${live.length - CAP} more`);
        }
        lines.push(
          React.createElement(TooltipLine, {
            key: "history",
            label: "history  ",
            labelSize: HEADER_FONT,
            children: [
              ...(histChildren.length > 0 ? histChildren : ["(no readings)"]),
              ` → `,
              React.createElement(
                "span",
                { key: "h", style: { fontWeight: 700, color: k.hist >= 0 ? UP_COLOR : DOWN_COLOR } },
                signed1(k.hist),
              ),
              ` · ${esc(k.state)}${amp}`,
            ],
          }),
        );
      }
      // continuous: every dim a rule — the dim's exact config weight,
      // its reading at today, the tilt it added; then the factor the
      // decision actually carried. A row recorded before the explicit
      // per-dim entries carries only the combined face.
      if (k.continuous) {
        const contChildren: ReactNode[] = [];
        k.continuous.forEach((e, i) => {
          if (i > 0) contChildren.push(" · ");
          contChildren.push(nameSpan(`cn${i}`, esc(e.name)));
          contChildren.push(` ×${fmtDimWeight(e.weight)} `);
          contChildren.push(confSpan(e.score, `cs${i}`, 2));
          contChildren.push("→tilt ");
          contChildren.push(confSpan(e.tilt, `ct${i}`, 2));
        });
        const scale = k.scale ?? k.today?.scale ?? null;
        lines.push(
          React.createElement(TooltipLine, {
            key: "continuous",
            label: "continuous  ",
            labelSize: HEADER_FONT,
            children: [
              ...contChildren,
              ...(scale !== null ? [` · ×${scale.toFixed(2)}`] : []),
            ],
          }),
        );
      } else if (k.today) {
        lines.push(
          React.createElement(TooltipLine, {
            key: "continuous",
            label: "continuous  ",
            labelSize: HEADER_FONT,
            children: esc(
              `val ${signed2(k.today.val)} · risk ${signed2(k.today.risk)}`
              + (k.today.pos != null ? ` · pos ${signed2(k.today.pos)}` : "")
              + `→tilt ${signed2(k.today.tilt)} · ×${k.today.scale.toFixed(2)}`,
            ),
          }),
        );
      }
    }
  } else if (human) {
    // Binary decision — the reason IS the trigger's explanation; the
    // shared segment grammar breaks it into sub-rows (never one
    // 300-char line).
    const [first, ...rest] = splitReasonRows(human);
    if (first) {
      lines.push(React.createElement(TooltipLine, {
        key: "sig",
        label: "reason  ",
        labelSize: HEADER_FONT,
        children: esc(first),
      }));
      for (const seg of rest) {
        lines.push(React.createElement(TooltipLine, {
          key: `seg-${seg.slice(0, 24)}`,
          children: `· ${esc(seg)}`,
        }));
      }
    }
  }
  return lines;
}

/** The day's OHLCV table for a decision tooltip — its own house
 *  section: O / H / L / C on one row, the day's Amount (the repo's
 *  volume) on the next; null when the date carries no bar. */
export function OhlcVRows({
  row,
}: {
  row: StrategyOhlcRow | null | undefined;
}): ReactNode {
  if (!row) return null;
  const cells: Array<[string, number | null]> = [
    ["O", row.open],
    ["H", row.high],
    ["L", row.low],
    ["C", row.close],
  ];
  const havePrice = cells.some(([, v]) => v != null && Number.isFinite(v));
  if (!havePrice && !(row.trading_amount != null && Number.isFinite(row.trading_amount))) {
    return null;
  }
  return (
    <>
      <TooltipSectionTitle>OHLCV</TooltipSectionTitle>
      <TooltipCells>
        {cells.map(([label, v]) =>
          v != null && Number.isFinite(v) ? (
            <span key={label}>
              {label}{" "}
              <span style={{ fontWeight: 600 }}>{fmtNum(v, 4)}</span>
            </span>
          ) : null,
        )}
      </TooltipCells>
      {row.trading_amount != null && Number.isFinite(row.trading_amount) && (
        <TooltipLine>
          Amount <span style={{ fontWeight: 600 }}>{fmtNum(row.trading_amount / 1e8, 2)}</span> 亿
        </TooltipLine>
      )}
    </>
  );
}
