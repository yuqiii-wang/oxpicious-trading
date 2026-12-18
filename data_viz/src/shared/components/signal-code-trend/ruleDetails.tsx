/**
 * ruleDetails — the shared RULE DETAILS render of the analysis
 * signals scope (pure over a SignalRule row — module-scope so callers
 * can pass it identity-stable into ExpandedTable's expandedContent).
 * The 2026-10-21 text diet: ONE prose sentence (the family document's
 * sub-signal meaning) over ONE KeyValueTable — the pair/rule
 * construction rows (legs · response · trigger · gate · scale ·
 * episodes · entry) with the latest measured performance snapshot as
 * the captioned second section (verdict · evidence · confidence).
 *
 * Consumers: SignalRulesPanel (the per-code rules panel — Recent
 * Movements / Options) and PortfolioSignalRulesPanel (the portfolio
 * tier's coordinated member rows — Hedge Pairs) render the SAME
 * block, so a rule's story reads identically on every surface.
 */
import type { ReactNode } from "react";
import { Box } from "@mui/material";

import type {
  SignalCompounding,
  SignalCompoundingPair,
  SignalRule,
} from "@/lib/api-client";

import KeyValueTable, {
  type KeyValueRow,
  MeaningLine,
} from "@/shared/components/key-value-table";
import {
  compoundingOf,
  isCompoundingRule,
  pairOf,
  pairWindowRows,
  partnerLabel,
} from "./ruleParams";

/** pct with a unicode minus, 2dp — null-safe for the digest lines. */
export const fmtPct = (v: number | null | undefined): string | null =>
  v == null ? null : `${v >= 0 ? "" : "−"}${Math.abs(v).toFixed(2)}%`;

type SignalCompoundingPopulation = SignalCompounding["plain"];

/** "n=12 · ▲ 0.68%" — one population of a co-fire twin's evidence. */
const populationWord = (p: SignalCompoundingPopulation | null | undefined):
 string | null =>
  p == null ? null
    : `n=${p.n} · ${p.dir_ave_pct >= 0 ? "▲" : "▼"} ${fmtPct(p.dir_ave_pct)}`;

const pooledWord = (pooled: NonNullable<SignalCompounding["pooled"]>): string =>
  `n=${pooled.n} · ▲ ${fmtPct(pooled.dir_ave_pct)}`
  + (pooled.t_stat != null ? ` · t ${pooled.t_stat.toFixed(2)}` : "")
  + ` · ${pooled.passed ? "passed" : "not passed"}`;

/** The compounding table of a PAIR VIEW-ROW (a "<signal-1> + <signal-2>"
 *  rule — the cell x one partner family): the pair's population, the
 *  cell's triggers WITHOUT the family, then the cell's own context. */
const pairRows = (pair: SignalCompoundingPair, c: SignalCompounding,
                 twin: SignalRule): Array<KeyValueRow | null> => {
  const two = partnerLabel(pair.family);
  return [
    // a pair across the options co-fire window names its grain (the
    // partner's same-side signal within the prior N traded rows); a
    // same-day pair reads the default sentence
    {
      label: "rule",
      value: pairWindowRows(pair) > 0
        ? `this cell + ${two} · same side within the prior ${pairWindowRows(pair)} rows (options co-fire window)`
        : `this cell + ${two} · same side, same day (whatever else fires)`,
    },
    {
      label: `with ${two}`,
      value: `${populationWord(pair)} · gate ${pair.passed ? "✓" : "✗"}`
        + (pair.sample_scale < 1 ? ` · conf ×${pair.sample_scale.toFixed(2)}` : ""),
    },
    pair.rest != null
      ? { label: `without ${two}`, value: populationWord(pair.rest) }
      : null,
    { label: "plain", value: populationWord(c.plain) },
    { label: "co-fire (any family)", value: populationWord(c.cofire) },
    pair.pooled != null
      ? { label: "pooled", value: pooledWord(pair.pooled) }
      : null,
    { label: "twin", value: `${twin.rule_entry} · measured through ${c.as_of}` },
  ];
};

/** "MA Cross 42 · ▲ 1.23% ✓" — one pair rule's token on a cell's
 *  pairs row (valid pairs carry the mark). */
const pairToken = (p: SignalCompoundingPair): string =>
  `${partnerLabel(p.family)} ${p.n} · ${p.dir_ave_pct >= 0 ? "▲" : "▼"} `
  + `${fmtPct(p.dir_ave_pct)}${p.valid ? " ✓" : ""}`;

/** The compounding table's rows — the co-fire twin's evidence beside its
 *  plain cell's populations (PARAM-CENTRIC: one token line per row); a
 *  pair view-row reads its own pair first. */
const compoundingRows = (twin: SignalRule): Array<KeyValueRow | null> => {
  const c = compoundingOf(twin);
  if (c == null) return [];
  const pair = pairOf(twin);
  if (pair != null) return pairRows(pair, c, twin);
  const partner = c.partners?.top_family != null
    ? `${partnerLabel(c.partners.top_family)} ×${((c.partners.top_share ?? 0) * 100).toFixed(0)}%`
    : null;
  const pooled = c.pooled;
  const pairs = c.pairs ?? [];
  return [
    {
      label: "rule",
      value: `≥ ${c.min_families} families same side${(c.window_rows ?? 0) > 0 ? ` within the prior ${c.window_rows} rows` : ""} · `
        + `${(c.cofire_share * 100).toFixed(0)}% of the cell's triggers`,
    },
    { label: "plain", value: populationWord(c.plain) },
    {
      label: "co-fire",
      value: `${populationWord(c.cofire)}`
        + ` · gate ${c.gate.passed ? "✓" : "✗"}`
        + (c.gate.sample_scale < 1
          ? ` · conf ×${c.gate.sample_scale.toFixed(2)}` : ""),
    },
    c.lone != null
      ? { label: "lone", value: populationWord(c.lone) }
      : null,
    c.conflict != null
      ? { label: "with opposite side", value: populationWord(c.conflict) }
      : null,
    partner != null
      ? {
          label: "partner",
          value: `${partner} · mean ${c.partners.mean_families.toFixed(1)} families`,
        }
      : null,
    pairs.length > 0
      ? {
          label: "pairs",
          value: [...pairs]
            .sort((a, b) => partnerLabel(a.family).localeCompare(partnerLabel(b.family)))
            .map(pairToken).join(" · "),
        }
      : null,
    pooled != null ? { label: "pooled", value: pooledWord(pooled) } : null,
    { label: "twin", value: `${twin.rule_entry} · measured through ${c.as_of}` },
  ];
};

/** rule_params.response → the response leg's words (the portfolio
 *  families' coordination vocabulary; anything else → no row). */
const RESPONSE_WORDS: Record<string, string> = {
  inverse_vol_pair_portfolio: "the inverse-vol pair portfolio (both legs)",
  strong_leg: "the strong leg — sign(ratio_z) picks it same day",
  laggard_leg: "the laggard leg — sign(ratio_z) picks it same day",
  own_price: "the cell's own price",
};

/** The rule's details — the one-sentence meaning, the construction
 *  table, and the measured performance section. `twin` (2026-12-15) is
 *  the cell's CO-FIRE TWIN row (signal_rules.is_compounding — the rules
 *  panel folds each twin into its plain cell's expansion); a twin row
 *  expanded on its own carries its own block. */
export function ruleDetails(
  r: SignalRule,
  opts?: { twin?: SignalRule | null },
): ReactNode {
  const twin = opts?.twin ?? (isCompoundingRule(r) ? r : null);
  // a PAIR VIEW-ROW (the compounding filter's "<signal-1> + <signal-2>"
  // rule) reads its own pair
  const pair = twin != null ? pairOf(twin) : null;
  const knowledge = r.document.sub_signals?.[r.signal_sub_type] ?? null;
  const gate = r.rule_params.gate;
  const ungated = gate?.ungated === true;
  const conf = r.rule_params.confidence;
  const reentry = [
    r.rule_params.reentry_trend_split === true ? "trend-aware" : null,
    r.rule_params.reentry_cell_split === true ? "cell-split" : null,
  ].filter(Boolean).join(" · ");
  const response = r.rule_params.response != null
    ? RESPONSE_WORDS[String(r.rule_params.response)] ?? null
    : null;
  // (the variant-axes boost stamps — rule_params.pe_boosted /
  // ohlcv_boosted — left the rows with the 2026-11-01 axes unlink)
  // composite pair codes carry the legs in the code itself ('A~B')
  const legs = r.code.includes("~")
    ? r.code.split("~").join(" + ")
    : null;

  const construction: Array<KeyValueRow | null> = [
    legs != null ? { label: "legs", value: legs } : null,
    response != null ? { label: "response", value: response } : null,
    {
      label: "trigger",
      value: knowledge?.trigger != null
        ? String(knowledge.trigger)
        : "(see family doc)",
    },
    {
      label: "gate",
      value: ungated
        ? "observational (ungated)"
        : `dir_ave ≥ ${gate?.min_pct ?? "—"}% @ floor ${gate?.sample_floor ?? "—"}`,
    },
    conf?.depth_factor != null
      ? {
          label: "scale",
          value: `×${conf.depth_factor} of breach depth`
            + (conf.depth_cap != null ? ` · cap ×${conf.depth_cap}` : ""),
        }
      : null,
    {
      label: "episodes",
      value: `K=${String(r.rule_params.episode_merge_days ?? "—")}`
        + (reentry ? ` · re-entry ${reentry}` : ""),
    },
    {
      label: "entry",
      value: `${r.rule_entry} · emitted ${r.created_at}`,
    },
  ];

  // -- the measured half: the latest dated performance snapshot ----
  const m = r.rule_params.measure;
  const floor = gate?.sample_floor;
  const starved = !ungated && floor != null && m?.n_episodes != null
    && m.n_episodes < floor;
  const confScale = starved && floor
    ? Math.min((m?.n_episodes ?? 0) / floor, 1)
    : null;
  const evidence: string[] = [];
  if (m?.n_episodes != null) evidence.push(`n=${m.n_episodes}`);
  if (m?.dir_ave_pct != null) {
    // sign-aware arrow — a failed twin / pair (or a reject cell) reads
    // its negative evidence as a fall, never "▲ −0.58%"
    evidence.push(`${m.dir_ave_pct >= 0 ? "▲" : "▼"} ${fmtPct(m.dir_ave_pct)}`);
  }
  if (m?.hit_rate != null) evidence.push(`hit ${(m.hit_rate * 100).toFixed(0)}%`);
  if (m?.dir_std_pct != null) evidence.push(`σ ${fmtPct(m.dir_std_pct)}`);
  if (m?.t_stat != null) evidence.push(`t ${m.t_stat.toFixed(2)}`);

  const performance: Array<KeyValueRow | null> = [
    {
      label: "verdict",
      value: ungated
        ? "observational — never a trading row"
        : r.is_valid
          ? "gate PASSED"
            + (confScale != null && confScale < 1
              ? ` · conf ×${confScale.toFixed(2)}`
              : "")
          : isCompoundingRule(r)
            // a CO-FIRE TWIN (or one of its pair rules) whose population
            // stayed under the bar / failed the pooled tier — recorded,
            // never traded
            ? (pair != null
                ? `compounding gate FAILED — ${partnerLabel(pair.family)} does not compound here`
                : "co-fire gate FAILED — compounding does not hold here")
            : gate?.reject_bar_pct != null
            // the REJECT tier (engines/reject.py, 2026-11-16): the best
            // candidate measured a NEGATIVE dir_ave — the rows carry the
            // real action at negative confidence, advice AGAINST taking
            // it at this price
            ? "gate REJECTED — evidence against the action here"
              + (confScale != null && confScale < 1
                ? ` · conf ×${confScale.toFixed(2)}`
                : "")
            : "pending",
    },
    evidence.length > 0 ? { label: "evidence", value: evidence.join(" · ") } : null,
    conf?.base_pct != null
      ? {
          label: "confidence",
          value: `base ${fmtPct(conf.base_pct)}`
            + (r.is_in_portfolio ? " · sourced by portfolio" : ""),
        }
      : r.is_in_portfolio
        ? { label: "confidence", value: "sourced by portfolio" }
        : null,
  ];

  const compounding = twin != null ? compoundingRows(twin) : [];

  return (
    <Box sx={{ p: 1, px: 1.5 }}>
      {knowledge?.meaning
        ? <MeaningLine>{String(knowledge.meaning)}</MeaningLine>
        : <MeaningLine>(no sub-signal knowledge in the document)</MeaningLine>}
      <KeyValueTable rows={construction} />
      <KeyValueTable
        rows={performance}
        caption={`performance — latest snapshot${
          r.performance_as_of ? ` (through ${r.performance_as_of})` : ""}`}
      />
      {compounding.length > 0 && (
        <KeyValueTable
          rows={compounding}
          caption={pair != null
            ? `compounding — this cell's triggers with ${partnerLabel(pair.family)} on the same side`
            : "compounding — the cell's triggers when another family fires the same side"}
        />
      )}
    </Box>
  );
}
