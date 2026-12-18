/**
 * SignalRulesPanel — the RULES surface of the signals era (2026-10-15,
 * merged 2026-10-19): ONE row per RULE CELL of the picked code
 * (analysis_signals.signal_rules — the (sub signal · trend · regime ·
 * action) key). The table's columns show the CONSTANT rule — the sub
 * signal, the action chip (ramped by the measured base), the trend /
 * regime split axes, the breach BAR definition and the engine entry;
 * EXPANDING a row reveals the cell's measured PERFORMANCE — the latest
 * dated snapshot of analysis_signals.history_signal_performance
 * (merged per cell by the API): the gate verdict line, the evidence
 * (episodes · blended dir_ave · hit · σ · t), the POOLED evidence
 * tier's full block (decay curve + expanding-year legs), the
 * confidence base, the boost base and the as-of date — alongside the
 * family KNOWLEDGE (the document's sub-signal meaning + trigger) and
 * the constant parameter digest (K, reentry flags, gate bars, scale).
 *
 * Replaces the retired depth-response CURVE overlay (SignalOverlayPanel
 * + signalOverlayOption, retired with the signal_curves /
 * signal_thresholds tables 2026-10-14): where the overlay drew a fitted
 * μ(s) shape, the rules tier STATES the constant bar and the measured
 * evidence per cell — the trend column IS the per-PK asymmetry axis
 * (the same sub signal measures different bars in different trends).
 *
 * Rendered on the SHARED ExpandedTable: the expanded-table grammar +
 * per-column HEADER FILTERS (the trend / regime columns carry ticks
 * menus — a colored dot per label, matching the cells' own accents),
 * header tooltips are the shared InfoMark `info` descriptions, and the
 * expansion rides the shared table's caller-owned expansion slot
 * (expandedRowKey + expandedContent; an outside expansion scrolls its
 * row into view — the host chart's marker click bolds the same cell).
 * The family pick is the HOST panel's (one pick drives rules + markers
 * + history). The expansion block is the SHARED ruleDetails renderer
 * (./ruleDetails — the same block the portfolio tier's member rows
 * expand), so a rule's story reads identically on every surface.
 *
 * THE CO-FIRE TWINS (2026-12-15, signal_rules.is_compounding): the
 * pipeline's compounding pass writes, beside each plain trading cell,
 * the SAME rule restricted to the day-sides where another detection
 * family fires the same side — the EVIDENCE variant the co-fire study
 * asked for (same-side co-occurrence compounds). By default
 * (`collapseTwins`) each twin FOLDS into its plain cell's row: the
 * table keeps one row per cell, the Evidence column gains a "co-fire"
 * fragment (the twin's own n · dir_ave) and the expansion a compounding
 * table (plain / co-fire / lone / with-opposite-side / partner /
 * pooled + the PAIR RULES tokens); `collapseTwins={false}` lists each
 * twin as its own marked row. A rule set without twins renders exactly
 * as before.
 *
 * THE COMPOUNDING VIEW (2026-12-15, user-directed "add a filter in short
 * term move is compounding, then show the rule name as <signal-1> +
 * <signal-2>, e.g., RSI + MA Cross"): `pairRules` swaps the table to the
 * pair rules — each twin's compounding.pairs listed as its own row
 * (compoundingPairRows builds the view-rows: the pair's evidence and
 * verdict swapped in), the Sub signal column naming the rule
 * "<signal-1> + <signal-2>" with the cell's sub word as the muted
 * suffix, the expansion the pair's compounding table. The host's
 * family pick stays signal-1. `pairFamily` narrows the view to the
 * pair rules naming that family on EITHER side (the options scope,
 * 2026-12-16). A pair across an options family rides the OPTIONS
 * CO-FIRE WINDOW (compounding.pairs[].window_rows — the partner's
 * same-side signal within the prior N traded rows, not necessarily
 * the same day): its row wears the "w≤Nr" token, the definition on
 * hover; the same-day pairs carry no token.
 *
 * THE FAMILY OVERRIDES (2026-12-14, user-directed "for custom signals
 * to get refactored to reference short term movs rules"): the panel is
 * GENERIC over a minimal rule-cell row, and every genuinely
 * family-specific piece rides an OPTIONAL prop whose DEFAULT is the
 * Short-Term Movs rendering above — the Custom tier's rules panel
 * (pages/Signals/Custom) renders through THIS component, passing its
 * no-action Valid/Evidence/Bar branches, its expansion and its caption
 * words, instead of maintaining a parallel column set. The defaults
 * read the SignalRule fields (rule_params / performance_as_of); a
 * caller whose rows are not SignalRules overrides exactly those cells.
 */
import { useCallback, useMemo, type ReactNode } from "react";
import { Box, Paper, Typography, useTheme } from "@mui/material";
import { useDocs } from "@/shared/docs";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import { SignalActionChip } from "@/shared/components/signal-action";
import { regimeAccentColor } from "@/shared/charts/regimeBands";
import type { SignalRule } from "@/lib/api-client";
import {
  TREND_COLOR,
  RegimeWord,
  TrendChip,
} from "./cellContext";
import { signalRecordName } from "./families";
import {
  compoundingOf,
  compoundingPairName,
  compoundingPairRows,
  isCompoundingRule,
  pairOf,
  pairSubWord,
  pairWindowRows,
  pairWindowWord,
  partnerLabel,
  ruleBarLabel,
  ruleBaseKey,
  ruleCellKey,
} from "./ruleParams";
import { ruleDetails } from "./ruleDetails";
import { tickDotItem } from "./tickDotItem";

/** The DEFAULT columns' read of the row — the Short-Term Movs cells
 *  are typed against SignalRule; a family that restates a column's
 *  render never lands here for that column (every column reading
 *  rule_params is overridden by such a caller). */
const stm = (r: unknown): SignalRule => r as SignalRule;

/** The minimal rule-cell row the panel renders — SignalRule satisfies
 *  it verbatim; the Custom tier's CustomRule satisfies it too (its
 *  evidence rides `params`, which the family overrides read). */
export interface SignalRuleCell {
  signal_sub_type: string;
  trend: string;
  regime_state: string;
  action: string;
  is_valid: boolean;
  rule_entry: string;
  /** signal_rules.is_compounding — true on a CO-FIRE TWIN (2026-12-15);
   *  absent on rows of families that carry no such axis (the Custom
   *  tier's rows) — read as false. */
  is_compounding?: boolean;
}

export interface SignalRulesPanelProps<R extends SignalRuleCell = SignalRule> {
  /** The code's rule cells (server-ordered: family, sub, trend, regime,
   *  action) — ALREADY family-filtered by the host's SIGNAL pick. The
   *  measured performance rides each row (the API-merged latest
   *  history_signal_performance snapshot). */
  rules: R[];
  /** The currently expanded cell key ("sub|trend|regime|action"), one
   *  at a time; null = none. Drives the expansion AND the host chart's
   *  bolded cell. */
  expandedKey: string | null;
  onExpandedKeyChange: (key: string | null) => void;
  /** The cell key (the expansion key + the row key) — default
   *  ruleCellKey ("sub|trend|regime|action"). */
  ruleKey?: (r: R) => string;
  /** The as-of date the caption's "measured through" names — default
   *  the row's performance_as_of (the API-merged snapshot). */
  asOfOf?: (r: R) => string | null | undefined;
  /** Per-column overrides — merged into the default STM columns (a
   *  family restates only its changed `info` / `render`; the column
   *  keys, labels, aligns and the trend / regime ticks filters stay
   *  the shared ones). */
  columnsOverride?: Partial<
    Record<
      | "sub"
      | "action"
      | "valid"
      | "trend"
      | "regime"
      | "bar"
      | "evidence"
      | "entry",
      Partial<ExpandedTableColumn<R>>
    >
  >;
  /** The expanded-row renderer — default the shared ruleDetails (with
   *  the row's folded co-fire twin, 2026-12-15). */
  expandedContent?: (r: R) => ReactNode;
  /** The caption's words (see the default below). */
  captionTitle?: string;
  captionCountNoun?: string;
  captionValidNote?: string;
  captionTail?: string;
  /** The empty-state node. */
  emptyState?: ReactNode;
  /** Whether the expanded row also wears the selected styling (the
   *  host chart's marker emphasis); default true. */
  highlightSelected?: boolean;
  /** CO-FIRE TWIN rows (signal_rules.is_compounding, 2026-12-15) FOLD
   *  into their plain cell's row — the cell keeps one row and its
   *  Evidence column gains a "co-fire" fragment, the expansion the
   *  compounding table. default true; false lists each twin as its own
   *  marked row. No twin rows → no effect (byte-identical). */
  collapseTwins?: boolean;
  /** THE COMPOUNDING VIEW (2026-12-15): list the PAIR RULES — each
   *  co-fire twin's compounding.pairs as its own row named
   *  "<signal-1> + <signal-2>" (the family pick stays signal-1) — in
   *  place of the plain cells. default false (the plain cells, twins
   *  folded per collapseTwins). Under the default the caption words
   *  switch to the pair vocabulary unless the host passes its own. */
  pairRules?: boolean;
  /** THE COMPOUNDING VIEW's family narrowing (2026-12-16): list only
   *  the pair rules that name this family on either side — the cell
   *  (signal-1) or the partner (signal-2). The OPTIONS scope passes its
   *  pick so a regular cell + the picked options family lists beside the
   *  options cells' own pairs. default undefined = every pair rule. */
  pairFamily?: string;
}

export default function SignalRulesPanel<R extends SignalRuleCell>({
  rules,
  expandedKey,
  onExpandedKeyChange,
  ruleKey = (r: R): string => ruleCellKey(stm(r)),
  asOfOf,
  columnsOverride,
  expandedContent,
  captionTitle,
  captionCountNoun,
  captionValidNote,
  captionTail,
  emptyState,
  highlightSelected = true,
  collapseTwins = true,
  pairRules = false,
  pairFamily,
}: SignalRulesPanelProps<R>) {
  const theme = useTheme();
  // the caption's default words follow the view (a host's own words win)
  const title = captionTitle
    ?? (pairRules ? "Compounding rules" : "Signal rules");
  const noun = captionCountNoun ?? (pairRules ? "pair rule" : "cell");
  const validNote = captionValidNote ?? (pairRules
    ? "(the pair's own gate + the pooled tier on buys)"
    : "(gate-passed, future returns ≥ the side's bar)");
  const tail = captionTail ?? (pairRules
    ? "— <signal-1> cell + <signal-2> family, same side, same day; click a row for the pair's evidence"
    : "— one per (sub · trend · regime · action); click a row for the rule's knowledge and its measured performance");

  // the compounding view: the twins' pair rules as the rows (a host
  // enabling it renders SignalRule rows — the plain families' cells;
  // the cast is the panel's `stm` convention for its STM-only pieces)
  const pairRows = useMemo(
    () => (pairRules
      ? compoundingPairRows(rules as unknown as SignalRule[], pairFamily) as unknown as R[]
      : []),
    [rules, pairRules, pairFamily],
  );
  // the co-fire twins fold into their plain cell (one row per CELL; the
  // twin rides the row's Evidence fragment + expansion) — a twin whose
  // plain cell is not in the rows stays listed on its own
  const { baseRows, twinOf } = useMemo(() => {
    const twins = new Map<string, R>();
    if (pairRules) return { baseRows: pairRows, twinOf: twins };
    if (!collapseTwins) return { baseRows: rules, twinOf: twins };
    const plainKeys = new Set(
      rules.filter((r) => !isCompoundingRule(stm(r)))
        .map((r) => ruleBaseKey(stm(r))),
    );
    const base: R[] = [];
    for (const r of rules) {
      if (!isCompoundingRule(stm(r)) || !plainKeys.has(ruleBaseKey(stm(r)))) {
        base.push(r);
      } else {
        twins.set(ruleBaseKey(stm(r)), r);
      }
    }
    return { baseRows: base, twinOf: twins };
  }, [rules, collapseTwins, pairRows, pairRules]);

  const nCells = baseRows.length;
  const nSubs = useMemo(
    () => new Set(baseRows.map((r) => r.signal_sub_type)).size,
    [baseRows],
  );
  const nValid = useMemo(
    () => baseRows.filter((r) => r.is_valid).length,
    [baseRows],
  );
  const nTwins = twinOf.size;
  const asOf = useMemo(
    () =>
      baseRows.reduce<string | null>(
        (acc, r) => {
          const d = asOfOf
            ? (asOfOf(r) ?? null)
            : (stm(r).performance_as_of ?? null);
          return d ?? acc;
        },
        null,
      ),
    [baseRows, asOfOf],
  );

  const handleRowClick = useCallback(
    (r: R) => {
      const key = ruleKey(r);
      onExpandedKeyChange(expandedKey === key ? null : key);
    },
    [expandedKey, onExpandedKeyChange, ruleKey],
  );

  // the default expansion: the shared ruleDetails with the row's folded
  // co-fire twin (null where the cell has none)
  const renderExpanded = useCallback(
    (r: R): ReactNode =>
      expandedContent != null
        ? expandedContent(r)
        : ruleDetails(stm(r), { twin: stm(twinOf.get(ruleKey(r)) ?? null) }),
    [expandedContent, ruleKey, twinOf],
  );

  const docs = useDocs();
  const columns = useMemo<ExpandedTableColumn<R>[]>(() => {
    const trendDot = tickDotItem(
      (v) => theme.palette[TREND_COLOR[v] ?? "secondary"].main,
    );
    const regimeDot = tickDotItem((v) => regimeAccentColor(v));
    // the STM defaults (the columnsOverride entries restate only what a
    // family renders differently)
    const defaults: ExpandedTableColumn<R>[] = [
      {
        key: "sub",
        label: "Sub signal",
        render: (r) => {
          // a PAIR VIEW-ROW names "<signal-1> + <signal-2>" (bold) with
          // the cell's own sub word as the muted suffix
          const pairName = pairOf(stm(r)) != null
            ? (compoundingPairName(stm(r)) ?? null)
            : null;
          // a pair across the OPTIONS CO-FIRE WINDOW: the window token
          // (the grain is on hover — a same-day pair wears nothing)
          const windowWord = pairName != null
            ? pairWindowWord(pairOf(stm(r)))
            : "";
          return (
            <Box component="span" sx={{ whiteSpace: "nowrap" }}>
              {pairName != null ? (
                <>
                  <Box component="span" sx={{ fontWeight: 600 }}>
                    {pairName}
                  </Box>
                  <Box
                    component="span"
                    sx={{
                      color: "text.secondary",
                      ml: 0.5,
                      fontSize: "0.7rem",
                    }}
                  >
                    {" "}
                    · {pairSubWord(stm(r))}
                  </Box>
                  {windowWord !== "" && (
                    <Box
                      component="span"
                      title={`options co-fire window — ${partnerLabel(pairOf(stm(r))?.family ?? "")} fired the same side within the prior ${pairWindowRows(pairOf(stm(r)))} traded rows of the code (not necessarily the same day)`}
                      sx={{
                        color: "info.main",
                        ml: 0.5,
                        fontSize: "0.7rem",
                        fontWeight: 600,
                      }}
                    >
                      {" "}
                      · {windowWord}
                    </Box>
                  )}
                </>
              ) : (
                signalRecordName(stm(r).signal_type, r.signal_sub_type)
              )}
              {pairName == null && isCompoundingRule(stm(r)) && (
                // a twin listed on its own row (collapseTwins off / no
                // plain cell in the rows) — the variant marker
                <Box
                  component="span"
                  sx={{
                    color: "info.main",
                    ml: 0.5,
                    fontSize: "0.7rem",
                    fontWeight: 600,
                  }}
                >
                  {" "}
                  · co-fire
                </Box>
              )}
              {typeof stm(r).rule_params?.kind === "string" && (
                <Box
                  component="span"
                  sx={{
                    color: "text.secondary",
                    ml: 0.5,
                    fontSize: "0.7rem",
                  }}
                >
                  {" "}
                  · {String(stm(r).rule_params?.kind)}
                </Box>
              )}
            </Box>
          );
        },
      },
      // the compounding view: signal-2 as its own column with a ticks
      // filter (narrow a cell's pairs to one partner family)
      ...(pairRules ? [{
        key: "partner",
        label: "+ Signal",
        filter: {
          type: "ticks" as const,
          value: (r: R) => partnerLabel(pairOf(stm(r))?.family ?? ""),
        },
        render: (r: R) => partnerLabel(pairOf(stm(r))?.family ?? ""),
      } as ExpandedTableColumn<R>] : []),
      {
        key: "action",
        label: "Action",
        render: (r) => (
          <SignalActionChip
            action={r.action}
            // the chip's ramp reads the 1..100 (bp) scale — feed the
            // measured base × 100 (the performance snapshot's dir_ave)
            confidence={
              (stm(r).rule_params?.confidence?.base_pct ?? 1) * 100
            }
            rejected={stm(r).rule_params?.gate?.ungated === true}
          />
        ),
      },
      {
        key: "valid",
        label: "Valid",
        align: "center",
        info: docs.text("ui.signal-rules.col.valid"),
        render: (r) =>
          r.is_valid ? (
            <Box
              component="span"
              sx={{ color: theme.palette.success.main, fontWeight: 700 }}
            >
              ✓
            </Box>
          ) : (
            <Box component="span" sx={{ color: "text.disabled" }}>
              —
            </Box>
          ),
      },
      {
        key: "trend",
        label: "trend",
        align: "center",
        filter: {
          type: "ticks",
          value: (r) => r.trend,
          renderItem: trendDot,
        },
        render: (r) => <TrendChip trend={r.trend} />,
      },
      {
        key: "regime",
        label: "regime",
        align: "center",
        filter: {
          type: "ticks",
          value: (r) => r.regime_state,
          renderItem: regimeDot,
        },
        render: (r) => <RegimeWord regime={r.regime_state} />,
      },
      {
        key: "bar",
        label: "Bar",
        info: docs.text("ui.signal-rules.col.bar"),
        render: (r) => ruleBarLabel(stm(r).rule_params?.bar_def),
      },
      {
        key: "evidence",
        label: "Evidence",
        info: docs.text("ui.signal-rules.col.evidence"),
        render: (r) => {
          const m = stm(r).rule_params?.measure;
          const ungated = stm(r).rule_params?.gate?.ungated === true;
          const dirAve = m?.dir_ave_pct;
          const twin = isCompoundingRule(stm(r))
            ? null
            : (twinOf.get(ruleKey(r)) ?? null);
          const twinBlock = twin == null ? null : compoundingOf(stm(twin));
          const coFire = twin != null && twinBlock != null
            ? { twin, c: twinBlock }
            : null;
          return (
            <Box component="span" sx={{ whiteSpace: "nowrap" }}>
              {m?.n_episodes != null && (
                <Box component="span" sx={{ mr: 0.75 }}>
                  n={m.n_episodes}
                </Box>
              )}
              {dirAve != null && (
                <Box
                  component="span"
                  sx={{
                    fontWeight: 600,
                    color: ungated
                      ? "text.secondary"
                      : dirAve >= 0
                        ? theme.palette.success.main
                        : theme.palette.error.main,
                    mr: 0.75,
                  }}
                >
                  {dirAve >= 0 ? "▲ " : "▼ "}
                  {dirAve.toFixed(2)}%
                </Box>
              )}
              {m?.hit_rate != null && (
                <Box component="span" sx={{ color: "text.secondary" }}>
                  hit {(m.hit_rate * 100).toFixed(0)}%
                </Box>
              )}
              {coFire != null && (
                // the cell's folded CO-FIRE TWIN: its own population's
                // evidence (a twin that failed its gate reads muted)
                <Box
                  component="span"
                  title="co-fire — this cell's triggers on the days another family fires the same side"
                  sx={{
                    ml: 0.75,
                    pl: 0.75,
                    borderLeft: "1px solid",
                    borderColor: "divider",
                  }}
                >
                  <Box
                    component="span"
                    sx={{
                      color: coFire.twin.is_valid ? "info.main" : "text.disabled",
                      mr: 0.5,
                      fontWeight: 600,
                    }}
                  >
                    co-fire
                  </Box>
                  n={coFire.c.cofire.n}
                  <Box
                    component="span"
                    sx={{
                      fontWeight: 600,
                      ml: 0.5,
                      color: coFire.twin.is_valid
                        ? coFire.c.cofire.dir_ave_pct >= 0
                          ? theme.palette.success.main
                          : theme.palette.error.main
                        : "text.disabled",
                    }}
                  >
                    {coFire.c.cofire.dir_ave_pct >= 0 ? "▲ " : "▼ "}
                    {Math.abs(coFire.c.cofire.dir_ave_pct).toFixed(2)}%
                  </Box>
                </Box>
              )}
            </Box>
          );
        },
      },
      {
        key: "entry",
        label: "Entry",
        render: (r) => (
          <Typography variant="caption" color="text.secondary">
            {r.rule_entry.replace(/Entry$/, "")}
          </Typography>
        ),
      },
    ];
    if (columnsOverride == null) return defaults;
    return defaults.map((col) => {
      const over = columnsOverride[col.key];
      return over == null ? col : { ...col, ...over };
    });
  }, [docs, theme, columnsOverride, twinOf, ruleKey, pairRules]);

  const nValidTwins = useMemo(
    () => [...twinOf.values()].filter((t) => t.is_valid).length,
    [twinOf],
  );
  return (
    <Paper variant="outlined" sx={{ p: 1.25 }}>
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ display: "block", mb: 0.75, px: 0.5 }}
      >
        {title} · {nSubs} sub signal{nSubs === 1 ? "" : "s"} · {nCells}{" "}
        {noun}
        {nCells === 1 ? "" : "s"} · {nValid} valid {validNote}
        {nTwins > 0 && (
          <>
            {" · "}
            <Box
              component="span"
              title="co-fire twins — each cell's triggers on the days another family fires the same side (signal_rules.is_compounding)"
              sx={{ color: "info.main", fontWeight: 600 }}
            >
              {nTwins} co-fire twin{nTwins === 1 ? "" : "s"}
            </Box>
            {" "}
            ({nValidTwins} valid)
          </>
        )}{" "}
        · measured through {asOf ?? "—"} {tail}
      </Typography>
      <ExpandedTable
        columns={columns}
        rows={baseRows}
        rowKey={ruleKey}
        maxHeight={320}
        enableFilters
        filterScopeDeps={[baseRows]}
        onRowClick={handleRowClick}
        selectedRowKey={highlightSelected ? expandedKey : undefined}
        expandedRowKey={expandedKey}
        expandedContent={renderExpanded}
        emptyState={
          emptyState ?? (
            <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
              {pairRules
                ? "No compounding rules for this family — a pair needs the cell's triggers with one partner family on the same side to reach the sample floor."
                : "No rule cells shipped for this code — run the signals pipeline to measure cells."}
            </Typography>
          )
        }
      />
    </Paper>
  );
}
