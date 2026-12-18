/**
 * The singleton run's SIGNAL MARKS — the fired-but-turned-off signals and
 * the no-action marks the strategy plot overlays beside its executed
 * decisions.
 *
 * Three-state marker vocabulary on the confidence sign (user-directed
 * 2026-12-17: "if in training analysis signals are turned off after
 * training, the training should set confidence to zeros, then on zero
 * confidence should show light color buy/sell markers on plot … and to
 * show explicitly no action as negative confidence as cross signs"):
 *   - confidence 0 (state "off") — the signal FIRED but the run's TRAINED
 *     kernel turned its gate dim off (the family / individual custom rule
 *     at resolved weight 0). The blend already treats these as zero
 *     confidence (`_kernel/pipeline.py` skips weight-0 dims; the bar lands
 *     at state inactive); here they are SURFACED at confidence 0 so the
 *     plot can draw them as the light buy/sell triangles.
 *   - confidence < 0 (state "no_action") — the negative-confidence tier of
 *     the run's families (the migrated no-action rule sub types + the
 *     reject rows in history_signals, and the custom tier's ADMITTED marks
 *     — the same rows the run's custom algo suppresses by). Drawn as the
 *     veto ✕.
 *
 * Everything is derived READ-SIDE from the run's stored identity (params
 * echo + the analysis_signals tables): no run writes, no schema change,
 * and every historical run / run-history selection qualifies. The Python
 * blend and trainer are untouched — "turned off ⇒ confidence 0" already
 * exists there; this module only makes it visible.
 */
import { querySqlView } from "@api/lib/sql-views";
import { LABEL_CODE } from "../infra/label-codes.js";
import { formatDate, toNum } from "../infra/db.service.js";
import type { StrategySignalMark } from "../../../shared/types.js";

/** The individual custom-rule dims the gate may carry — the TS mirror of
 *  the PER-SIDE dims in strategy/factors_and_algos/_kernel/gate_dims.py
 *  (CUSTOM_RULE_SUB_TYPES × DIM_SIDES since 2026-12-17: 6600
 *  open_close_gap, 6601 ema6_slope_gap, 6603 ema6_slope_deacceleration,
 *  each buy + sell; the netted `custom:<sub>` key is retired and a
 *  stored map naming it turns nothing off — the blend ignores it too).
 *  The no-action subs 6604..6611 are advice, never replayable, no dim. */
const CUSTOM_RULE_DIM_SIDES = [
  { sub: 6600, side: "buy" as const },
  { sub: 6600, side: "sell" as const },
  { sub: 6601, side: "buy" as const },
  { sub: 6601, side: "sell" as const },
  { sub: 6603, side: "buy" as const },
  { sub: 6603, side: "sell" as const },
] as const;

/** The custom tier's fixed negative mark confidence — the TS mirror of
 *  NO_JUMP_CONF_BP (analysis/analysis_signals/custom/config.py): every
 *  custom no-action row carries the same −150bp. */
const CUSTOM_MARK_CONFIDENCE = -150;

/** The families whose gate presence is ONLY their individual rule dims —
 *  the TS mirror of RULE_DIM_FAMILIES in _kernel/data_definitions.py. */
const RULE_DIM_FAMILIES = new Set(["custom"]);

/**
 * The DISPLAYED run's families, parsed off its strategy_name — the TS
 * mirror of the Python identity formats (portfolio.py portfolio_name):
 * binary "macd" / "macd_ft10", mixed "portfolio:macd+mov_rsi_ft10".
 * A solo mode (oracle) has no families → [].
 */
export function parseStrategyFamilies(strategyName: string | null | undefined): string[] {
  if (!strategyName || strategyName.startsWith("oracle")) return [];
  const base = strategyName.startsWith("portfolio:")
    ? strategyName.slice("portfolio:".length)
    : strategyName;
  return base
    .replace(/_ft\d+$/, "")
    .split(/[+,]/)
    .map((f) => f.trim())
    .filter((f) => f.length > 0);
}

/** The gate map a params dump carries — `params.kernel.gate`
 *  ({dim key: weight}); null when the run is untrained / pre-kernel. */
function kernelGateMap(
  params: Record<string, unknown> | null,
): Record<string, number> | null {
  const kernel = params?.kernel;
  if (!kernel || typeof kernel !== "object") return null;
  const gate = (kernel as Record<string, unknown>).gate;
  if (!gate || typeof gate !== "object") return null;
  return gate as Record<string, number>;
}

/** The gate dims the kernel turned OFF, per the closed-world weight
 *  resolution — the TS mirror of `gate_weights_of` /
 *  `gate_dim_weights_of` (strategy/factors_and_algos/_kernel/config.py:
 *  a NON-EMPTY map is a closed world — a family it does not name is out
 *  of the gate at weight 0; extras — the individual custom rules'
 *  PER-SIDE dims — default to 0 even when named nowhere). A NEUTRAL /
 *  untrained run (absent or empty map) turns NOTHING off: the equal
 *  blend is every family at 1.0. Compounding dims are never an off
 *  source — the family's own dim carries the event whatever the
 *  co-fire weight. */
export function resolveOffSignals(
  families: string[],
  params: Record<string, unknown> | null,
): { offFamilies: string[]; offCustomFires: CustomFireOff[] } {
  const gate = kernelGateMap(params);
  if (!gate || Object.keys(gate).length === 0) {
    return { offFamilies: [], offCustomFires: [] };
  }
  const offFamilies = families.filter(
    (f) => !RULE_DIM_FAMILIES.has(f) && (gate[f] ?? 0) <= 0,
  );
  const offCustomFires = families.includes("custom")
    ? CUSTOM_RULE_DIM_SIDES.filter(
        (d) => (gate[`custom:${d.sub}:${d.side}`] ?? 0) <= 0,
      ).map((d) => ({ sub: d.sub, action: d.side }))
    : [];
  return { offFamilies, offCustomFires };
}

// ---------------------------------------------------------------------------
//  DB rows + fetch
// ---------------------------------------------------------------------------
interface SignalMarkRow {
  date: string | Date;
  action: string | null;
  family: string | null;
  sub_label: string | null;
  confidence: string | number;
}

/** One custom-rule dim turned OFF — the (rule, side) pair the view's
 *  off leg matches (the action rides the 'action' domain's codes). */
interface CustomFireOff {
  sub: number;
  action: "buy" | "sell";
}

/** The custom tier's ADMITTED no-action marks — the LONG form (one row
 *  per (code, date, rule); several rules may mark one day-side). */
interface CustomMarkRow {
  code: string;
  date: string | Date;
  signal_sub_type: number;
  na_buy: number;
  na_sell: number;
}

/**
 * The displayed run's signal marks — see the module docstring. Empty for
 * debt (no kernel, no marks) and for solo modes (oracle).
 */
export async function fetchSignalMarks(
  seqId: number,
  strategyName: string | null | undefined,
  params: Record<string, unknown> | null,
  secType: string,
  code: string,
): Promise<StrategySignalMark[]> {
  if (secType === "debt") return [];
  const families = parseStrategyFamilies(strategyName);
  if (families.length === 0) return [];
  const { offFamilies, offCustomFires } = resolveOffSignals(families, params);

  const [markRows, customRows] = await Promise.all([
    querySqlView<SignalMarkRow>("strategy/_shared/signal_marks", {
      seq_id: seqId,
      families,
      off_families: offFamilies,
      off_custom_subs: offCustomFires.map((f) => f.sub),
      off_custom_actions: offCustomFires.map(
        (f) => LABEL_CODE.action[f.action],
      ),
    }),
    families.includes("custom")
      ? querySqlView<CustomMarkRow>("strategy/kernel/custom_no_action_marks", {
          sec_type_code: LABEL_CODE.sec_type[secType],
          buy_code: LABEL_CODE.action.buy,
          sell_code: LABEL_CODE.action.sell,
          codes: [code],
        })
      : Promise.resolve([] as CustomMarkRow[]),
  ]);

  const marks: StrategySignalMark[] = [];
  for (const r of markRows) {
    const confidence = toNum(r.confidence) ?? 0;
    if (r.action !== "buy" && r.action !== "sell") continue;
    marks.push({
      date: formatDate(r.date),
      action: r.action,
      state: confidence < 0 ? "no_action" : "off",
      family: r.family ?? "?",
      sub_label: r.sub_label,
      confidence,
    });
  }
  // The LONG marks rows fold per (date, side): several rules may mark
  // one day-side, the day draws ONE veto per side.
  const marked = new Set<string>();
  for (const r of customRows) {
    const date = formatDate(r.date);
    if (toNum(r.na_buy)) marked.add(`${date}|buy`);
    if (toNum(r.na_sell)) marked.add(`${date}|sell`);
  }
  for (const key of marked) {
    const [date, action] = key.split("|") as [string, "buy" | "sell"];
    marks.push({
      date, action, state: "no_action",
      family: "custom", sub_label: null, confidence: CUSTOM_MARK_CONFIDENCE,
    });
  }
  marks.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  return marks;
}
