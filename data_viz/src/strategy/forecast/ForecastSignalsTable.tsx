/**
 * ForecastSignalsTable — the forecast register as a STRATEGY-DECISION
 * list: ONE parent row per (SCENARIO, CODE) — the scenario is the σ rung
 * (−kσ / +kσ) — grouped SCENARIO-major in the σ-ladder order (−1σ → +1σ
 * → −2σ → …), code ASC inside each scenario (a heavier rung opens every
 * scenario block). The parent row IS the singleton strategy's verdict
 * under that scenario (the register's trigger_no 0 DECISION row,
 * strategy.forecast_next_day): the action chip with the consolidated
 * confidence, the kernel blend's state + raw gate score, the engine's
 * execution reading, and the day's events' BUY / SELL AGGREGATED
 * CONFIDENCE (the per-dim detail lives in the expansion). Clicking a
 * row expands it to THE MODEL CONFIG TRIGGER — the decision's resolved
 * kernels as the Model Configs template's three tables (gate · history
 * · continuous, full contents), each carrying the `confidence` column:
 * what that kernel actually read / fired on the decision bar — plus the
 * code's signal trend chart. One row expanded at a time. A scenario the
 * strategy decides nothing on is its own muted "no action" row.
 *
 * Rows of the RETIRED rule-cell logic (before 2026-12-14: no decision
 * row / no model config) group the same way but render as a "legacy"
 * row listing the old per-cell rows — Run Forecast re-registers them.
 *
 * Each row carries its own sec_type (the Forecast page merges the equity
 * registers under the portfolio nav's scope All): the debt-vs-close
 * formatting and the expansion chart read the ROW GROUP's sec_type — a
 * (scenario, code) group's rows always share the code, hence the type.
 *
 * The WATCH column (given `onToggleWatch`) ticks a code onto the SHARED
 * strategy.watch_list — the Portfolio page's list (2026-12-15) — rendered
 * on each code's FIRST visible group row (one checkbox per code); the
 * row's `watched` flag and the page's watched_only fetch serve the Watch
 * List Selected mode.
 */
import { Fragment, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Checkbox,
  Chip,
  CircularProgress,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from "@mui/material";
import { SignalActionChip } from "@/shared/components/signal-action";
import { SignalCodeTrendChart } from "@/shared/components/signal-code-trend";
import { regimeAccentColor } from "@/shared/charts/regimeBands";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { fmtDate } from "@/shared/datetime";
import type { CodeTrendSecType } from "@/ui/OhlcChart";
import type { ForecastModelConfig, StrategySecType } from "@shared/types";
import {
  fetchDebtRoofFloor,
  type ForecastNextDayRow,
} from "@/lib/api-client";
import { parseMixReason } from "@/strategy/_common/mixReason";
import { MixEvidence } from "@/strategy/_common/MixEvidence";
// The kernel-weights kit — the Model Configs template; the forecast
// renders its TRIGGER variant (the gate's dims with what fired).
import { KernelWeights, type KernelGateTrigger } from "@/shared/components/kernel-weights/KernelWeights";
import {
  familiesOfStrategyName,
  parseKernel,
} from "@/shared/components/kernel-weights/kernels";
import { forecastInputsLag } from "./inputsHorizon";
import {
  buildCurveSignalOption,
  CURVE_RULE_TYPES,
  evaluateCurveRoofFloorRule,
  type CurveRuleTypeId,
} from "@/analysis/pages/Debt/chartOption/curveSignalOption";

/** A register row stamped with the sec_type whose fetch produced it —
 *  the Forecast page merges the equity registers (and reads the debt one)
 *  under the portfolio nav, so formatting + the expansion chart key on
 *  the row itself rather than a page-level scope. */
export type ForecastRow = ForecastNextDayRow & { sec_type: StrategySecType };

/** A NUMERIC column as a number (the pg driver hands numerics over as
 *  text); null / undefined stay null. */
function num(v: number | null | undefined): number | null {
  return v == null ? null : Number(v);
}

const signed = (v: number, digits: number): string =>
  `${v >= 0 ? "+" : ""}${v.toFixed(digits)}`;

function splitDebtCode(code: string): { curve: string; tenor: string } | null {
  const sep = code.lastIndexOf("_");
  if (sep <= 0 || sep >= code.length - 1) return null;
  return { curve: code.slice(0, sep), tenor: code.slice(sep + 1) };
}

function subTypeToCurveRuleId(sub: string | null): CurveRuleTypeId {
  if (sub === "debt_rf_touch") return "touch";
  if (sub === "debt_rf_trendline_reject") return "trendline_reject";
  return "reject";
}

function DebtForecastExpansionChart({
  code,
  subType,
}: {
  code: string;
  subType: string | null;
}) {
  const themeMode = useChartThemeMode();
  const parsed = useMemo(() => splitDebtCode(code), [code]);
  const { data, loading, error } = useChartData(
    () =>
      parsed
        ? fetchDebtRoofFloor(parsed.curve, parsed.tenor)
        : Promise.resolve(null),
    [parsed],
  );
  const typeId = subTypeToCurveRuleId(subType);
  const typeDef =
    CURVE_RULE_TYPES.find((t) => t.id === typeId) ?? CURVE_RULE_TYPES[0];
  const option = useMemo(() => {
    const lines = data?.lines ?? [];
    const estimates = data?.estimates ?? [];
    if (lines.length === 0 || estimates.length !== lines.length) {
      return null;
    }
    const evaluation = evaluateCurveRoofFloorRule(lines, estimates, typeId);
    return buildCurveSignalOption(
      lines,
      estimates,
      evaluation,
      typeDef,
      themeMode,
      null,
    ).option;
  }, [data, typeId, typeDef, themeMode]);

  return (
    <BaseChart
      variant="bare"
      loading={loading}
      error={error ? `Failed to load yield curve: ${error}` : null}
      option={option}
      emptyText={`No yield curve data for ${code}`}
      height={320}
    />
  );
}

/** The σ rung label (−kσ / +kσ) — the scenario's name. */
function rungLabel(direction: string, sigmaMult: number): string {
  return `${direction === "down" ? "−" : "+"}${sigmaMult}σ`;
}

/** The rung's σ-ladder position: sigma_mult ASC (±1 → ±2 → ±3), down
 *  before up. */
function rungOrder(direction: string, sigmaMult: number): number {
  return sigmaMult * 2 + (direction === "down" ? 0 : 1);
}

/** The table's row order — scenario-major (the σ ladder: −1σ → +1σ →
 *  −2σ → …), code ASC inside a scenario, trigger_no ASC inside a
 *  (scenario, code). */
function sortRows(rows: ForecastRow[]): ForecastRow[] {
  return [...rows].sort(
    (a, b) =>
      rungOrder(a.direction, a.sigma_mult) -
        rungOrder(b.direction, b.sigma_mult) ||
      a.code.localeCompare(b.code) ||
      a.trigger_no - b.trigger_no,
  );
}

/** True when a decision row was written by the strategy's-own-signal
 *  logic (it carries the model config it was made under). */
const isDecisionRow = (r: ForecastRow): boolean =>
  r.trigger_no === 0 && (r.model_config ?? null) != null;

/** One parent group per (scenario, code): the strategy's DECISION row
 *  (trigger_no 0), the constituent family events (trigger_no ASC) and
 *  whether the group still holds rows of the retired rule-cell logic. */
interface ScenarioCodeGroup {
  /** (anchor, scenario, code) — the expansion identity. */
  key: string;
  /** (anchor, scenario) — the block a new group opens. */
  scenarioKey: string;
  /** The singleton strategy's verdict under the scenario (null = a
   *  legacy group: rows of the retired rule-cell logic). */
  decision: ForecastRow | null;
  /** The picked-up family events that fed the gate that day. */
  events: ForecastRow[];
  /** Legacy only: the old per-cell rows (trigger_no > 0; the old
   *  trigger_no 0 marker row is only the group's representative). */
  legacyCells: ForecastRow[];
  /** The anchor date + scenario constants every row of the group carries. */
  rep: ForecastRow;
}

function groupByScenarioCode(
  rows: ForecastRow[],
): ScenarioCodeGroup[] {
  // insertion-ordered — the scenario-major sort's order
  const groups = new Map<string, ScenarioCodeGroup>();
  for (const row of sortRows(rows)) {
    const scenarioKey =
      `${row.anchor_date}|${row.direction}|${row.sigma_mult}`;
    const key = `${scenarioKey}|${row.code}`;
    let g: ScenarioCodeGroup | undefined = groups.get(key);
    if (!g) {
      g = { key, scenarioKey, decision: null, events: [], legacyCells: [], rep: row };
      groups.set(key, g);
    }
    if (isDecisionRow(row)) g.decision = row;
    else if (row.trigger_no > 0) (g.decision ? g.events : g.legacyCells).push(row);
  }
  return [...groups.values()];
}

/** The Scenario cell — the σ rung + the projected close, the anchor's
 *  scenario stats in the tooltip. Indented + regular weight on the
 *  legacy expansion rows, flush + bold on the parent rows. */
function scenarioCell(
  s: ForecastNextDayRow,
  isDebt: boolean,
  indented = false,
) {
  const tooltipLines = isDebt
    ? [
        `anchor ${fmtDate(s.anchor_date)}`,
        `base yield ${Number(s.base_close).toFixed(4)}%`,
        `σ20 ${(Number(s.sigma_20d_pct) * 100).toFixed(2)}bp`,
        `shift ${Number(s.forecast_change_pct) >= 0 ? "+" : ""}${(Number(s.forecast_change_pct) * 100).toFixed(2)}bp`,
      ]
    : [
        `anchor ${fmtDate(s.anchor_date)}`,
        `base close ${Number(s.base_close).toFixed(2)}`,
        `σ20 ${Number(s.sigma_20d_pct).toFixed(3)}%`,
        `change ${Number(s.forecast_change_pct) >= 0 ? "+" : ""}${Number(s.forecast_change_pct).toFixed(2)}%`,
      ];
  return (
    <Tooltip title={tooltipLines.join(" · ")} arrow>
      <TableCell sx={{ whiteSpace: "nowrap", pl: indented ? 6 : 2 }}>
        <Box component="span" sx={{ fontWeight: indented ? 400 : 600 }}>
          {rungLabel(s.direction, s.sigma_mult)}
        </Box>
        <Box component="span" sx={{ color: "text.secondary", ml: 1 }}>
          {isDebt
            ? `${Number(s.forecast_close).toFixed(4)}%`
            : Number(s.forecast_close).toFixed(2)}
        </Box>
      </TableCell>
    </Tooltip>
  );
}

/** The Code cell — the code with its display name beside it. */
function codeCell(code: string, name: string | null) {
  return (
    <TableCell sx={{ whiteSpace: "nowrap" }}>
      {code}
      {name ? (
        <Box component="span" sx={{ color: "text.secondary", ml: 1 }}>
          {name}
        </Box>
      ) : null}
    </TableCell>
  );
}

/** The kernel blend's evidence of the decision row — the raw gate score
 *  (the ONLY action source), the history tensor's score, the state they
 *  resolved to and the factor the continuous kernels applied. */
function kernelTooltip(d: ForecastRow): string {
  const lines = [
    `gate ${signed(Number(d.gate_score ?? 0), 1)} — the gate dims' weighted average signal at the synthetic bar (the families, the individual custom rules and the co-fire dims the kernel names); it fires at |gate| ≥ the dust threshold`,
    `hist ${signed(Number(d.hist_score ?? 0), 1)} — the history (the descriptor tensor: lag days t-1..t-10 × Count / Total confidence / Single Max confidence readings × buy / sell); it only scales a fired gate`,
    `state ${d.kernel_state ?? "—"}`,
  ];
  if (d.kernel_scale != null) {
    lines.push(`× ${Number(d.kernel_scale).toFixed(2)} — the continuous kernels' applied factor`);
  }
  return lines.join("\n");
}

/** A constituent's FAMILY NAME as the gate knows it — the chip's label:
 *  the signal family on the equity scopes; on the debt scope the
 *  Roof/Floor rule's sub type (the three debt rules are debt_rf's sub
 *  types — there the family IS the sub type, and "debt_rf" alone named
 *  every debt chip alike). */
function factorName(e: ForecastRow): string {
  return (e.sec_type === "debt" ? e.signal_sub_type : e.signal_type)
    ?? e.signal_sub_type
    ?? `#${e.trigger_no}`;
}

/** THE MODEL CONFIG TRIGGER block of the expansion — the Model Configs
 *  template's trigger variant: the decision's resolved kernels in FULL
 *  (the same three tables the Model Configs dialog renders) with the
 *  GATE table's `trigger` column carrying, per dim, the confidence of
 *  the signal it fired on the decision bar (the constituent events are
 *  per family — the co-fire and the individual-rule dims never carry
 *  one). A dim the forecast cannot evaluate on a synthetic day FOR THIS
 *  CODE reads "· n/a" on its gate row. Plus the inputs horizon (a
 *  warning when the analysis signals tier sat a bar behind the anchor
 *  when the decision was made). */
function ModelConfigBlock({
  config,
  secType,
  anchorDate,
  events,
}: {
  config: ForecastModelConfig;
  secType: StrategySecType;
  /** The decision row's anchor date — the inputs horizon is read
   *  against it. */
  anchorDate?: string | null;
  /** The scenario's picked-up family events — the gate dims' triggers. */
  events: ForecastRow[];
}) {
  // the gate's columns = the strategy's own families (the config's
  // families list additionally names the kernel's dim keys — the
  // template derives those rows itself)
  const families = familiesOfStrategyName(config.strategy_name);
  const parsed = parseKernel(config.kernel, secType);
  if (parsed == null) return null;
  const evaluableOf = new Map(config.families.map((f) => [f.name, f.evaluable]));
  const firedOf = new Map(events.map((e) => [factorName(e), e]));
  const triggerOf = (key: string): KernelGateTrigger | undefined => {
    const e = firedOf.get(key);
    const v = e ? num(e.confidence) : null;
    return e != null && v != null && (e.action === "buy" || e.action === "sell")
      ? { value: v, action: e.action }
      : undefined;
  };
  const lags = forecastInputsLag(config, anchorDate);
  return (
    <Box>
      <Typography
        variant="caption"
        sx={{ fontWeight: 700, display: "block", mb: 0.5 }}
      >
        Model config trigger
      </Typography>
      <KernelWeights
        families={families}
        kernel={parsed}
        secType={secType}
        gateDimNote={(key) =>
          evaluableOf.get(key) === false
            ? "NOT evaluable on a synthetic day for this code (its trigger does not derive from the close, or the code carries no close-derivable cell of its family) — in the gate, but it never fires in a scenario"
            : undefined}
        triggerOf={triggerOf}
        historyTrigger={(desc, lag) => {
          const t = config.history_readings?.[desc]?.[String(lag)];
          return t
            ? { buy: Number(t.buy), sell: Number(t.sell) }
            : undefined;
        }}
        dimTrigger={(name) => {
          if (name === "position") return config.position_level ?? undefined;
          const v = config.dim_readings?.[name];
          return v == null ? undefined : Number(v);
        }}
        positionNote={
          "position = the buys accumulated since the last sell, on the 100 base: " +
          "each BUY adds its signal confidence (one full-confidence buy = 100), " +
          "any SELL is a full exit — the book resets to zero and the accumulation " +
          "restarts. Only the bars the engine would trade step it. The kernel's own " +
          "reference walk carries lots across partial sells; this trigger reads the " +
          "simplified walk."
        }
      />
      {lags ? (
        <Alert severity="warning" sx={{ mt: 1 }}>
          Made while the analysis signals tier was a bar behind: its
          events and trend reach {fmtDate(config.inputs_through ?? null)},
          the anchor is {fmtDate(anchorDate ?? null)} — the strategy&apos;s
          frame carried no event for the anchor bar yet. The next forecast
          pass after the tier catches up re-registers this decision.
        </Alert>
      ) : null}
    </Box>
  );
}

export function ForecastSignalsTable({
  rows,
  loading,
  onToggleWatch,
  watchBusy = null,
  emptyHint = "No forecast registered yet — click Run Forecast.",
}: {
  /** The register rows (the latest anchor per code, or one code's) —
   *  each stamped with the sec_type whose fetch produced it. */
  rows: ForecastRow[];
  loading: boolean;
  /** The watch-list tick handler — given, the Watch column renders the
   *  shared strategy.watch_list checkbox (the Portfolio page's list) on
   *  each code's first visible group row; omitted, the column stays
   *  empty. */
  onToggleWatch?: (
    secType: StrategySecType,
    code: string,
    watch: boolean,
  ) => void;
  /** The tick in flight ("sec_type|code") — its checkbox disabled. */
  watchBusy?: string | null;
  /** The empty-state sentence — the page overrides it on a scope Run
   *  Forecast cannot serve (no nightly singleton portfolio behind it). */
  emptyHint?: string;
}) {
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const groups = useMemo(() => groupByScenarioCode(rows), [rows]);

  if (loading && rows.length === 0) {
    return (
      <Box sx={{ display: "flex", justifyContent: "center", py: 6 }}>
        <CircularProgress size={28} />
      </Box>
    );
  }
  if (groups.length === 0) {
    return (
      <Box
        sx={{
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          alignItems: "center",
          py: 10,
          gap: 1,
        }}
      >
        <Typography variant="body2" color="text.secondary">
          {emptyHint}
        </Typography>
      </Box>
    );
  }
  return (
    <TableContainer component={Paper} variant="outlined">
      <Table size="small" stickyHeader>
        <TableHead>
          <TableRow>
            <Tooltip
              title="The reader's watch list (strategy.watch_list — the Portfolio page's list, shared): filled = on the list; click ticks / un-ticks the code"
              arrow
            >
              <TableCell align="center" sx={{ width: 56, minWidth: 56 }}>
                Watch
              </TableCell>
            </Tooltip>
            <Tooltip
              title="The σ scenario — the next-day close = base close × (1 ± k·σ20). Rows group by scenario, then code; each row is the singleton strategy's verdict under it"
              arrow
            >
              <TableCell>Scenario</TableCell>
            </Tooltip>
            <TableCell>Code</TableCell>
            <Tooltip
              title="What the singleton strategy would decide if the next day closed here — its kernel-blended consolidated action (the same blend its nightly run uses); null = the gate stayed under the dust threshold or the families netted out"
              arrow
            >
              <TableCell>Action</TableCell>
            </Tooltip>
            <Tooltip
              title="The strategy's consolidated |signal_confidence| — the BUY size / SELL fraction the engine would trade"
              arrow
            >
              <TableCell align="right">Conf</TableCell>
            </Tooltip>
            <Tooltip
              title="The kernel blend at the synthetic bar: its decision state (gate fires alone / amplified by an agreeing history / a disagreeing gate nullified / inactive) and the raw gate score"
              arrow
            >
              <TableCell>Kernel</TableCell>
            </Tooltip>
            <Tooltip
              title="The engine's execution reading: a BUY always fills (long-only); a SELL only into a position held min_holding_period bars past the last BUY — 'gated' marks a sell that would NOT"
              arrow
            >
              <TableCell align="center">exec</TableCell>
            </Tooltip>
            <Tooltip
              title={
                "The day-context regime of the scenario (the anchor's own " +
                "stats.market_regimes label — tomorrow approximated by " +
                "today, a documented approximation)"
              }
              arrow
            >
              <TableCell align="center">regime</TableCell>
            </Tooltip>
            <Tooltip
              title="The scenario day's picked-up events' confidence aggregated per side — the buy confidences summed vs the sell confidences (the expansion's Model config trigger shows them per dim)"
              arrow
            >
              <TableCell align="right">b/s confidence</TableCell>
            </Tooltip>
          </TableRow>
        </TableHead>
        <TableBody>
          {(() => {
            // The watch tick renders on each code's FIRST visible group
            // row — the list recurs a code across the scenario blocks
            // (scenario-major order), one checkbox per code.
            const watchSeen = new Set<string>();
            return groups.map((g, i) => {
            const expanded = expandedKey === g.key;
            // the group's register type — a group's rows share the code,
            // hence the sec_type (debt rows format yields, equity closes)
            const gIsDebt = g.rep.sec_type === "debt";
            // a scenario block's first row opens on a heavier rule
            const opensScenario =
              i > 0 && groups[i - 1].scenarioKey !== g.scenarioKey;
            const watchKey = `${g.rep.sec_type}|${g.rep.code}`;
            const firstOfCode = !watchSeen.has(watchKey);
            watchSeen.add(watchKey);
            return (
              <Fragment key={g.key}>
                <TableRow
                  hover
                  onClick={() => setExpandedKey(expanded ? null : g.key)}
                  sx={{
                    ...(opensScenario && {
                      "& .MuiTableCell-root": {
                        borderTop: "2px solid",
                        borderColor: "divider",
                      },
                    }),
                    cursor: "pointer",
                    ...(expanded && { backgroundColor: "action.hover" }),
                  }}
                >
                  {watchCell(g.rep, firstOfCode)}
                  {g.decision
                    ? decisionCells(g, gIsDebt)
                    : legacyParentCells(g.rep, gIsDebt, g.legacyCells.length)}
                </TableRow>
                {expanded && (
                  <TableRow>
                    <TableCell
                      colSpan={9}
                      sx={{ p: 0, border: "none", bgcolor: "background.default" }}
                    >
                      <Box sx={{ px: 1.5, py: 1.5 }}>
                        {g.decision ? (
                          <DecisionExpansion group={g} isDebt={gIsDebt} />
                        ) : (
                          <LegacyExpansion group={g} isDebt={gIsDebt} />
                        )}
                      </Box>
                    </TableCell>
                  </TableRow>
                )}
              </Fragment>
            );
            });
          })()}
        </TableBody>
      </Table>
    </TableContainer>
  );

  // -- the parent row: the strategy's decision ---------------------------

  /** The parent row's cells for a decision group: scenario, code, the
   *  strategy's action, its confidence, the kernel state, the execution
   *  reading, the regime and the day's events' b/s aggregated
   *  confidence (the expansion's Model config trigger carries the
   *  per-dim detail). */
  function decisionCells(g: ScenarioCodeGroup, isDebt: boolean) {
    const d = g.decision;
    if (!d) return null;
    const parsed = parseMixReason(d.signal_reason);
    const conf = num(d.confidence);
    const action = d.action == null ? null : d.action;
    const chip = action == null ? null : (
      <SignalActionChip action={action} confidence={conf == null ? null : Math.abs(conf)} />
    );
    const gated = action === "sell" && d.would_execute === false;
    const kernelState = d.kernel_state ?? "—";
    return (
      <>
        {scenarioCell(d, isDebt)}
        {codeCell(d.code, d.code_name)}
        <TableCell sx={{ whiteSpace: "nowrap" }}>
          {chip == null ? (
            <Box component="span" sx={{ color: "text.secondary", fontStyle: "italic" }}>
              no action
            </Box>
          ) : parsed.mix ? (
            <Tooltip title={<MixEvidence mix={parsed.mix} />} arrow>
              <span style={{ cursor: "help" }}>{chip}</span>
            </Tooltip>
          ) : (
            <Tooltip title={parsed.human || "The strategy's consolidated decision under this scenario"} arrow>
              <span style={{ cursor: "help" }}>{chip}</span>
            </Tooltip>
          )}
        </TableCell>
        <TableCell
          align="right"
          sx={{ whiteSpace: "nowrap", color: "text.secondary" }}
        >
          {conf == null ? "—" : conf.toFixed(1)}
        </TableCell>
        <Tooltip title={kernelTooltip(d)} arrow>
          <TableCell sx={{ whiteSpace: "nowrap" }}>
            <Chip
              size="small"
              variant={kernelState === "inactive" ? "outlined" : "filled"}
              color={kernelState === "inactive" ? "default" : "primary"}
              label={kernelState}
              sx={{ fontSize: "0.68rem", height: 20 }}
            />
            <Box
              component="span"
              sx={{ ml: 1, fontVariantNumeric: "tabular-nums", color: "text.secondary" }}
            >
              gate {signed(Number(d.gate_score ?? 0), 1)}
            </Box>
          </TableCell>
        </Tooltip>
        <TableCell align="center" sx={{ whiteSpace: "nowrap" }}>
          {action == null ? (
            <Box component="span" sx={{ color: "text.disabled" }}>—</Box>
          ) : (
            <>
              <Box component="span">{d.would_execute ? "yes" : "no"}</Box>
              {gated && (
                <Tooltip
                  title="The engine would NOT execute this sell — no position held min_holding_period bars past the last BUY"
                  arrow
                >
                  <Chip
                    size="small"
                    label="gated"
                    variant="outlined"
                    sx={{ ml: 0.5, height: 18, fontSize: "0.65rem" }}
                  />
                </Tooltip>
              )}
            </>
          )}
        </TableCell>
        <TableCell align="center">
          <Box
            component="span"
            sx={{
              color: regimeAccentColor(d.regime_state ?? "") ?? "text.disabled",
              fontWeight: 600,
            }}
          >
            {d.regime_state === "calm" ? "·" : d.regime_state ?? "·"}
          </Box>
        </TableCell>
        <TableCell
          align="right"
          sx={{ whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}
        >
          {(() => {
            // the day's picked-up events' confidence aggregated per side —
            // the raw material the gate nets (per dim: the expansion)
            if (g.events.length === 0) {
              return <Box component="span" sx={{ color: "text.disabled" }}>—</Box>;
            }
            let buy = 0.0;
            let sell = 0.0;
            let any = false;
            for (const e of g.events) {
              const v = num(e.confidence);
              if (v == null) continue;
              any = true;
              if (e.action === "buy") buy += v;
              else if (e.action === "sell") sell += v;
            }
            if (!any) {
              return <Box component="span" sx={{ color: "text.disabled" }}>—</Box>;
            }
            return (
              <Box component="span" sx={{ fontWeight: 600 }}>
                <Box component="span" sx={{ color: buy > 0 ? "success.main" : "text.disabled" }}>
                  b {buy.toFixed(1)}
                </Box>
                <Box component="span" sx={{ color: "text.disabled", mx: 0.5 }}>·</Box>
                <Box component="span" sx={{ color: sell > 0 ? "error.main" : "text.disabled" }}>
                  s {sell.toFixed(1)}
                </Box>
              </Box>
            );
          })()}
        </TableCell>
      </>
    );
  }

  /** The Watch column's cell — the tick rendered on each code's FIRST
   *  visible group row (the list recurs a code across the scenario
   *  blocks; one checkbox per code), empty on the rest and on the rows
   *  without a handler. The checkbox toggles the code on the SHARED
   *  strategy.watch_list (the Portfolio page's list — 2026-12-15); the
   *  click must not expand the row. */
  function watchCell(rep: ForecastRow, firstOfCode: boolean) {
    if (!firstOfCode || !onToggleWatch) {
      return <TableCell sx={{ width: 56, minWidth: 56 }} />;
    }
    const busy = watchBusy === `${rep.sec_type}|${rep.code}`;
    return (
      <TableCell
        align="center"
        sx={{ width: 56, minWidth: 56, py: 0.25 }}
        onClick={(e) => e.stopPropagation()}
      >
        <Tooltip
          title={
            rep.watched
              ? "on the watch list — click to un-tick"
              : "tick onto the watch list"
          }
          arrow
        >
          <Checkbox
            size="small"
            checked={rep.watched}
            disabled={busy}
            onChange={() => void onToggleWatch(rep.sec_type, rep.code, !rep.watched)}
            sx={{ p: 0.25 }}
          />
        </Tooltip>
      </TableCell>
    );
  }

  /** A legacy group's parent row (rows of the retired rule-cell logic):
   *  the scenario + code, a "legacy" marker, the old fired-cell count. */
  function legacyParentCells(
    s: ForecastNextDayRow,
    isDebt: boolean,
    count: number,
  ) {
    return (
      <>
        {scenarioCell(s, isDebt)}
        {codeCell(s.code, s.code_name)}
        <TableCell colSpan={6}>
          <Tooltip
            title="Rows of the retired rule-cell forecast (before 2026-12-14): which rule cells would trigger, not what the strategy decides. Run Forecast re-registers them under the strategy's decision"
            arrow
          >
            <Chip
              size="small"
              variant="outlined"
              color="warning"
              label={`legacy · ${count} fired cell(s)`}
              sx={{ fontSize: "0.68rem", height: 20 }}
            />
          </Tooltip>
        </TableCell>
      </>
    );
  }

  // -- the expansions -----------------------------------------------------

  /** The decision expansion: THE MODEL CONFIG TRIGGER (the kernels with
   *  each dim's confidence) + the trend chart. */
  function DecisionExpansion({
    group,
    isDebt,
  }: {
    group: ScenarioCodeGroup;
    isDebt: boolean;
  }) {
    const d = group.decision;
    if (!d) return null;
    return (
      <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
        {d.model_config && (
          <ModelConfigBlock
            config={d.model_config}
            secType={d.sec_type}
            anchorDate={d.anchor_date}
            events={group.events}
          />
        )}
        {isDebt ? (
          <DebtForecastExpansionChart code={d.code} subType={group.events[0]?.signal_sub_type ?? null} />
        ) : (
          <SignalCodeTrendChart
            secType={d.sec_type as CodeTrendSecType}
            code={d.code}
            name={d.code_name ?? undefined}
            anchorDate={d.anchor_date}
            height={320}
          />
        )}
      </Box>
    );
  }

  /** A legacy group's expansion: the old fired-cell rows + the chart. */
  function LegacyExpansion({
    group,
    isDebt,
  }: {
    group: ScenarioCodeGroup;
    isDebt: boolean;
  }) {
    const s = group.rep;
    const cells = group.legacyCells;
    return (
      <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
        <Typography variant="body2" color="text.secondary">
          Rows of the retired rule-cell forecast — which rule cells would
          trigger under this scenario, not what the strategy decides.
          Run Forecast re-registers them under the strategy&apos;s decision.
        </Typography>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Rule</TableCell>
              <TableCell>Side</TableCell>
              <TableCell align="right">Value</TableCell>
              <TableCell align="right">Bar</TableCell>
              <TableCell align="right">Conf</TableCell>
              <TableCell>regime</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {cells.map((r) => (
              <TableRow key={r.trigger_no}>
                <TableCell sx={{ whiteSpace: "nowrap" }}>
                  {r.signal_type} · {r.signal_sub_type}
                </TableCell>
                <TableCell>{r.action}</TableCell>
                <TableCell align="right">{num(r.signal_value)?.toFixed(4) ?? "—"}</TableCell>
                <TableCell align="right">{num(r.signal_threshold)?.toFixed(4) ?? "—"}</TableCell>
                <TableCell align="right">
                  {r.confidence_bp == null ? "—" : `${(r.confidence_bp / 100).toFixed(2)}%`}
                </TableCell>
                <TableCell>{r.regime_state === "calm" ? "·" : r.regime_state}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {isDebt ? (
          <DebtForecastExpansionChart code={s.code} subType={cells[0]?.signal_sub_type ?? null} />
        ) : (
          <SignalCodeTrendChart
            secType={s.sec_type as CodeTrendSecType}
            code={s.code}
            name={s.code_name ?? undefined}
            anchorDate={s.anchor_date}
            height={320}
          />
        )}
      </Box>
    );
  }
}
