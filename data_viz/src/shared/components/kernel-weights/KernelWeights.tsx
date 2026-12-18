/**
 * KernelWeights — THE MODEL CONFIGS TEMPLATE: a kernel set's three weight
 * tables, BY KERNEL AND DIMENSION (the Model Configs dialog's design,
 * 2026-12-15 user-directed "refactor the UI of model config to only keep
 * weights, shares and factors, remove redundant texts and notes and
 * descriptions to keep it concise"), extracted into the shared kit for
 * every surface that shows a kernel set — the dialog, the Forecast page's
 * Constituent factors (the model config the scenario decision was made
 * under), and the live signals later.
 *
 *   1 · GATE        one row per gate dim under its kernel group — custom
 *                   (the netted fires + the individual rules), short term
 *                   movs (the families), compounding (the co-fire
 *                   signals) — weight + share; the AMPLIFICATION its own
 *                   group's row.
 *   2 · HISTORY     one row per lag day t-1..t-10 under its kernel (the
 *                   descriptor — Count, Total confidence, Single Max
 *                   confidence) — the cell's buy / sell weights.
 *   3 · CONTINUOUS  one row per dim of the security type under its
 *       KERNELS     family (valuation / risk / position) — its weight.
 *
 * A weight is its number — 0 included (a family out of the gate, a cell
 * out of the history, a dim switched off). The three tables sit side by
 * side on a wide surface, wrapping on a narrow one. What each kernel
 * reads is the chips' / the pages' tooltips' business — never a table
 * caption.
 *
 * THE TRIGGER VARIANT ("Model config trigger", 2026-12-15): the three
 * tables each grow a `confidence` column with what the kernel actually
 * read / fired on the decision. GATE (`triggerOf`): the confidence of
 * the dim's fired signal there — the magnitude the gate consumed,
 * signed by the fired side; "—" when the dim did not fire. HISTORY
 * (`historyTrigger`): the lag day's actual reading per side — the buy
 * confidence and the sell confidence columns (the stamped
 * ``kernel_pot_*`` values, explicit 0.0 where the day read nothing).
 * CONTINUOUS KERNELS (`dimTrigger`): the dim's reference reading at the
 * decision (the analysis valuation / risk curve's as-of own-history
 * rank; the position dim its simplified level — the `positionNote`
 * InfoMark beside it explains the computation). The plain Model Configs
 * render (none of the props) has no such columns.
 */
import { Box, Table, TableBody, TableCell, TableHead, TableRow, Tooltip } from "@mui/material";
import { InfoMark } from "@/shared/components/description/InfoMark";
import {
  fmtLevel,
  GATE_KERNEL_ORDER,
  HISTORY_LAGS,
  NO_ACTION_RULES,
  POTENTIAL_SIDES,
  SEARCHED_HISTORY_DESCRIPTORS,
  gateDimGroup,
  gateDimsOf,
  historyKernelLabel,
  historyWeightOf,
  isParamsRecord,
  scopeDims,
  sharesOf,
  type KernelView,
} from "./kernels";
import { dimFamily } from "./kernelDims";
import { BlockHead, CELL, MONO, WeightCell } from "./kernelCells";

/** A dim the registry does not list (a payload trained elsewhere) rides
 *  under this family label. */
const UNREGISTERED = "unregistered";

/** The no-action admission group's tooltip — the admission contract +
 *  what the flags search (the marks view's bars + the admission stage,
 *  condensed). */
const NO_ACTION_ADMISSION_INFO =
  "The custom family's ADMITTED no-action marks (the Signals Custom " +
  "page's NO BUY / NO SELL rules) suppress the marked side's own fires " +
  "that day — family-local same-side, before the gate blend. Admission " +
  "(whole in strategy/kernel/custom_no_action_marks): the rule valid on " +
  "this security · ≥ 10 measured marked days · the declined action's " +
  "measured blend ≤ −0.25%. A day both sides fully marked nets to no " +
  "signal. Each rule carries a WEIGHT (Train Model's admission stage " +
  "searches it in the nine steps): 0 = the rule's marks out of the " +
  "pool, ≥ 1 = the marked side's fires drop, in between the fires " +
  "scale by 1 − weight; the strongest enabled marking rule's weight " +
  "wins the day-side. Absent = 1.";

/** One gate dim's TRIGGER on a decision — the confidence of the dim's
 *  fired signal there (the replay magnitude; undefined = the dim did
 *  not fire). */
export interface KernelGateTrigger {
  value: number;
  action: "buy" | "sell";
}

/** One lag day's TRIGGER reading — what the history kernel actually read
 *  on that bar per side (undefined = no reading stamped / the history
 *  was off). */
export interface KernelHistoryTrigger {
  buy: number;
  sell: number;
}

/** The trigger cell's face — the magnitude signed by the fired side. */
const fmtTrigger = (t: KernelGateTrigger): string =>
  `${t.action === "buy" ? "+" : "-"}${fmtLevel(t.value)}`;

export interface KernelWeightsProps {
  /** The strategy's signal families — the gate's columns (the SELECTION:
   *  the co-fire dims and the individual custom rules derive from it,
   *  an empty gate map the naive gate over exactly these). */
  families: readonly string[];
  /** The parsed kernel view (parseKernel's output). */
  kernel: KernelView;
  /** The security type — the continuous dims' registry scope (a scope
   *  default names the curve a v8–v10 payload leaves open). */
  secType: string;
  /** The run's `no_action` params block (the custom family's admitted
   *  marks suppression: `enabled` + the per-rule admission flags the
   *  Train Model admission stage searched). Provided = the NO-ACTION
   *  ADMISSION table renders beside the weight tables; omitted = no
   *  group (a run recorded before the feature). */
  noAction?: Record<string, unknown> | null;
  /** An optional per-gate-dim note (the forecast's synthetic-day
   *  evaluability): a dim with one renders an "· n/a" mark beside its
   *  label and carries the note on a tooltip. Default none — every
   *  existing surface renders without it. */
  gateDimNote?: (dimKey: string) => string | undefined;
  /** The trigger variant ("Model config trigger"): the confidence of
   *  each gate dim's fired signal on a decision. Provided = the GATE
   *  table grows the `trigger` column. Default none — no column. */
  triggerOf?: (dimKey: string) => KernelGateTrigger | undefined;
  /** The trigger variant's HISTORY column: what the history kernel read
   *  on a lag day per side (the stamped ``kernel_pot_*`` readings).
   *  Provided = the HISTORY table grows its own `trigger` column. */
  historyTrigger?: (desc: string, lag: number) => KernelHistoryTrigger | undefined;
  /** The trigger variant's CONTINUOUS column: the dim's reference
   *  reading at the decision (the analysis valuation / risk curve's
   *  as-of own-history rank; the position dim its simplified level).
   *  Provided = the CONTINUOUS KERNELS table grows its `trigger`
   *  column. */
  dimTrigger?: (dimName: string) => number | undefined;
  /** The position dim's computation note — an InfoMark ("?") beside the
   *  position row's dim label explains how the level is computed
   *  (the trigger variant's simplified walk). Default none. */
  positionNote?: string;
}

/** 1 · the GATE — BY KERNEL AND DIMENSION: one row per gate dim under its
 *  kernel group — custom (the netted fires + the individual rules), short
 *  term movs (the families), compounding (the co-fire signals) — each
 *  with its weight and its share of the gate's dim total, then the
 *  AMPLIFICATION as its own group's row. */
function GateTable({
  families,
  kernel,
  gateDimNote,
  triggerOf,
}: {
  families: string[];
  kernel: KernelView;
  gateDimNote?: (dimKey: string) => string | undefined;
  triggerOf?: (dimKey: string) => KernelGateTrigger | undefined;
}) {
  const dims = gateDimsOf(kernel, families);
  const dimShares = sharesOf(
    Object.fromEntries(dims.map((d) => [d.key, d.weight])));
  const rows = dims.map((d) => ({
    ...d,
    group: gateDimGroup(d),
    share: (dimShares[d.key] ?? 0) * 100,
    netted: d.kind === "family" && d.family === "custom",
  }));
  const groupRows = new Map<string, number>();
  for (const r of rows) groupRows.set(r.group, (groupRows.get(r.group) ?? 0) + 1);
  const ordered = GATE_KERNEL_ORDER
    .filter((g) => groupRows.has(g))
    .flatMap((g) => rows.filter((r) => r.group === g));
  const opened = new Set<string>();
  return (
    <Box>
      <BlockHead title="1 · GATE" />
      <Table size="small" sx={{ "& th, & td": CELL, width: "fit-content" }}>
        <TableHead>
          <TableRow>
            <TableCell>kernel</TableCell>
            <TableCell>dim</TableCell>
            <TableCell align="right">weight</TableCell>
            <TableCell align="right">share</TableCell>
            {triggerOf && (
              <Tooltip
                title="The confidence of this dim's fired signal on the decision bar — the magnitude the gate consumed, signed by the fired side; — when the dim did not fire"
                arrow
              >
                <TableCell align="right">confidence</TableCell>
              </Tooltip>
            )}
          </TableRow>
        </TableHead>
        <TableBody>
          {ordered.map((r) => {
            const opening = !opened.has(r.group);
            if (opening) opened.add(r.group);
            const note = gateDimNote?.(r.key);
            const label = r.netted ? "custom (netted)" : r.label;
            const trigger = triggerOf?.(r.key);
            return (
              <TableRow key={r.key} hover>
                {opening && (
                  <TableCell
                    rowSpan={groupRows.get(r.group) ?? 1}
                    sx={{ ...MONO, ...CELL, fontWeight: 600, whiteSpace: "nowrap", verticalAlign: "top" }}
                  >
                    {r.group}
                  </TableCell>
                )}
                <TableCell sx={{ ...MONO, ...CELL, fontWeight: 600, whiteSpace: "nowrap" }}>
                  {note ? (
                    <Tooltip title={note} arrow>
                      <span style={{ cursor: "help" }}>
                        {label}
                        <Box component="span" sx={{ color: "text.disabled", ml: 0.5, fontWeight: 400 }}>· n/a</Box>
                      </span>
                    </Tooltip>
                  ) : label}
                </TableCell>
                <WeightCell w={r.weight} />
                <TableCell align="right" sx={{ ...MONO, ...CELL, color: "text.secondary", whiteSpace: "nowrap" }}>
                  {`${r.share.toFixed(0)}%`}
                </TableCell>
                {triggerOf && (
                  <TableCell
                    align="right"
                    sx={{
                      ...MONO,
                      ...CELL,
                      fontWeight: trigger ? 600 : 400,
                      color: trigger ? (trigger.action === "buy" ? "success.main" : "error.main") : "text.disabled",
                      whiteSpace: "nowrap",
                    }}
                  >
                    {trigger ? fmtTrigger(trigger) : "—"}
                  </TableCell>
                )}
              </TableRow>
            );
          })}
          <TableRow>
            <TableCell sx={{ ...MONO, ...CELL, fontWeight: 600, whiteSpace: "nowrap" }}>amplification</TableCell>
            <TableCell sx={{ ...MONO, ...CELL, fontWeight: 600, whiteSpace: "nowrap" }}>amplify</TableCell>
            <TableCell align="right" sx={{ ...MONO, ...CELL, fontWeight: 700, color: "primary.main", whiteSpace: "nowrap" }}>
              {`×${fmtLevel(kernel.amplify)}`}
            </TableCell>
            <TableCell />
            {triggerOf && <TableCell />}
          </TableRow>
        </TableBody>
      </Table>
    </Box>
  );
}

/** The history table's KERNELS: the SEARCHED descriptors in registry
 *  order, then any other descriptor the kernel's rows name (`any` /
 *  `mean` — a row trained before they left the search — or one from
 *  outside the registry) in first-seen order. */
function historyColumns(kernel: KernelView): readonly string[] {
  const out: string[] = [...SEARCHED_HISTORY_DESCRIPTORS];
  for (const row of kernel.history) {
    if (!out.includes(row.desc)) out.push(row.desc);
  }
  return out;
}

/** 2 · the HISTORY — BY KERNEL AND DIMENSION: one row per lag day
 *  t-1..t-10 under its kernel (the descriptor — Count, Total confidence,
 *  Single Max confidence; a legacy descriptor names itself), each with
 *  the cell's buy / sell weight — and, in the trigger variant, the
 *  lag day's actual reading per side (what the kernel read there). */
function HistoryTable({
  kernel,
  historyTrigger,
}: {
  kernel: KernelView;
  historyTrigger?: KernelWeightsProps["historyTrigger"];
}) {
  const columns = historyColumns(kernel);
  const lagRows = new Map<string, number>();
  for (const desc of columns) lagRows.set(desc, HISTORY_LAGS.length);
  const opened = new Set<string>();
  return (
    <Box>
      <BlockHead title="2 · HISTORY" />
      <Table size="small" sx={{ "& th, & td": { ...CELL, px: 0.75 }, width: "fit-content" }}>
        <TableHead>
          <TableRow>
            <TableCell>kernel</TableCell>
            <TableCell>dim</TableCell>
            {POTENTIAL_SIDES.map((side) => (
              <TableCell key={side} align="right" sx={{ color: "text.secondary", fontSize: 10 }}>
                {side}
              </TableCell>
            ))}
            {historyTrigger && (
              <Tooltip
                title="What the history kernel actually read on that lag day — the descriptor's buy / sell confidence at t-k (the families' gate-weighted signals there); an explicit 0.0 when the day read nothing"
                arrow
              >
                <TableCell align="right" sx={{ color: "text.secondary", fontSize: 10 }}>
                  buy conf.
                </TableCell>
              </Tooltip>
            )}
            {historyTrigger && (
              <Tooltip
                title="What the history kernel actually read on that lag day — the descriptor's sell confidence at t-k; an explicit 0.0 when the day read nothing"
                arrow
              >
                <TableCell align="right" sx={{ color: "text.secondary", fontSize: 10 }}>
                  sell conf.
                </TableCell>
              </Tooltip>
            )}
          </TableRow>
        </TableHead>
        <TableBody>
          {columns.flatMap((desc) => (
            HISTORY_LAGS.map((lag) => {
              const opening = !opened.has(desc);
              if (opening) opened.add(desc);
              const t = historyTrigger?.(desc, lag);
              return (
                <TableRow key={`${desc}:${lag}`} hover>
                  {opening && (
                    <TableCell
                      rowSpan={lagRows.get(desc) ?? 1}
                      sx={{ ...MONO, ...CELL, px: 0.75, fontWeight: 600, whiteSpace: "nowrap", verticalAlign: "top" }}
                    >
                      {historyKernelLabel(desc)}
                    </TableCell>
                  )}
                  <TableCell sx={{ ...MONO, ...CELL, px: 0.75, fontWeight: 600, whiteSpace: "nowrap" }}>
                    {`t-${lag}`}
                  </TableCell>
                  {POTENTIAL_SIDES.map((side) => (
                    <WeightCell
                      key={`${desc}:${lag}:${side}`}
                      w={historyWeightOf(kernel, lag, desc, side)}
                    />
                  ))}
                  {historyTrigger && (
                    <TableCell
                      align="right"
                      sx={{
                        ...MONO,
                        ...CELL,
                        px: 0.75,
                        whiteSpace: "nowrap",
                        ...(t == null && { color: "text.disabled" }),
                      }}
                    >
                      {t == null ? "—" : t.buy.toFixed(1)}
                    </TableCell>
                  )}
                  {historyTrigger && (
                    <TableCell
                      align="right"
                      sx={{
                        ...MONO,
                        ...CELL,
                        px: 0.75,
                        whiteSpace: "nowrap",
                        ...(t == null && { color: "text.disabled" }),
                      }}
                    >
                      {t == null ? "—" : t.sell.toFixed(1)}
                    </TableCell>
                  )}
                </TableRow>
              );
            })
          ))}
        </TableBody>
      </Table>
    </Box>
  );
}

/** 3 · the CONTINUOUS KERNELS: one row per dim of the security type under
 *  its kernel family (the dims come registry-ordered, so a family's rows
 *  are contiguous) — its weight and, in the trigger variant, the dim's
 *  reference reading at the decision (the analysis curve's as-of rank;
 *  the position dim its simplified level — the "?" explains it). */
function ContinuousTable({
  kernel,
  secType,
  dimTrigger,
  positionNote,
}: {
  kernel: KernelView;
  secType: string;
  dimTrigger?: KernelWeightsProps["dimTrigger"];
  positionNote?: string;
}) {
  const dims = scopeDims(kernel, secType);
  const familyRows = new Map<string, number>();
  for (const d of dims) {
    const family = dimFamily(d.name) ?? UNREGISTERED;
    familyRows.set(family, (familyRows.get(family) ?? 0) + 1);
  }
  const opened = new Set<string>();
  return (
    <Box>
      <BlockHead title="3 · CONTINUOUS KERNELS" />
      <Table size="small" sx={{ "& th, & td": CELL, width: "fit-content" }}>
        <TableHead>
          <TableRow>
            <TableCell>kernel</TableCell>
            <TableCell>dim</TableCell>
            <TableCell align="right">weight</TableCell>
            {dimTrigger && (
              <Tooltip
                title="The dim's reference reading at the decision — the analysis valuation / risk curve's as-of own-history rank (the position dim: its simplified level, the ? beside it)"
                arrow
              >
                <TableCell align="right">confidence</TableCell>
              </Tooltip>
            )}
          </TableRow>
        </TableHead>
        <TableBody>
          {dims.map((d) => {
            const family = dimFamily(d.name) ?? UNREGISTERED;
            const opening = !opened.has(family);
            if (opening) opened.add(family);
            const t = dimTrigger?.(d.name);
            const isPosition = d.name === "position";
            return (
              <TableRow key={d.name} hover>
                {opening && (
                  <TableCell
                    rowSpan={familyRows.get(family) ?? 1}
                    sx={{ ...MONO, ...CELL, fontWeight: 600, whiteSpace: "nowrap", verticalAlign: "top" }}
                  >
                    {family}
                  </TableCell>
                )}
                <TableCell sx={{ ...MONO, ...CELL, fontWeight: 600, whiteSpace: "nowrap" }}>
                  {d.name}
                  {isPosition && positionNote && (
                    <InfoMark title="How position is computed" description={positionNote} />
                  )}
                </TableCell>
                <WeightCell w={d.weight} />
                {dimTrigger && (
                  <TableCell
                    align="right"
                    sx={{
                      ...MONO,
                      ...CELL,
                      whiteSpace: "nowrap",
                      ...(t == null && { color: "text.disabled" }),
                    }}
                  >
                    {t == null ? "—" : t.toFixed(3)}
                  </TableCell>
                )}
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </Box>
  );
}

/** 4 · the NO-ACTION ADMISSION (2026-12-17): the custom tier's admitted
 *  marks' per-rule WEIGHTS the study searched (the `no_action` params
 *  block — `rules`: one weight per admitted rule in the nine-step
 *  vocabulary, 0 = out of the pool, ≥ 1 = the full drop, in between a
 *  partial damp; a stored boolean true/false reads 1/0; absent = 1) +
 *  the global suppression toggle. One row per rule under its group, its
 *  weight a weight cell. Rendered only when the caller passes the
 *  block (every run recorded since the feature carries it). */
function NoActionTable({ noAction }: { noAction: Record<string, unknown> }) {
  const enabled = noAction.enabled !== false;
  const rules = isParamsRecord(noAction.rules) ? noAction.rules : {};
  const weightOf = (sub: number): number => {
    const v = rules[String(sub)];
    if (v === undefined) return 1;
    if (typeof v === "boolean") return v ? 1 : 0;
    return typeof v === "number" && Number.isFinite(v) ? v : 1;
  };
  return (
    <Box>
      <BlockHead title="4 · NO-ACTION ADMISSION" />
      <Table size="small" sx={{ "& th, & td": CELL, width: "fit-content" }}>
        <TableHead>
          <TableRow>
            <TableCell>kernel</TableCell>
            <TableCell>dim</TableCell>
            <TableCell align="right">weight</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {NO_ACTION_RULES.map(({ sub, name }, i) => (
            <TableRow key={sub} hover>
              {i === 0 && (
                <Tooltip
                  title={NO_ACTION_ADMISSION_INFO}
                  arrow
                >
                  <TableCell
                    rowSpan={NO_ACTION_RULES.length + 1}
                    sx={{ ...MONO, ...CELL, fontWeight: 600, whiteSpace: "nowrap", verticalAlign: "top", cursor: "help" }}
                  >
                    no-action
                  </TableCell>
                </Tooltip>
              )}
              <TableCell sx={{ ...MONO, ...CELL, fontWeight: 600, whiteSpace: "nowrap" }}>
                {name}
              </TableCell>
              <WeightCell w={enabled ? weightOf(sub) : 0} />
            </TableRow>
          ))}
          <TableRow hover>
            <TableCell sx={{ ...MONO, ...CELL, fontWeight: 600, whiteSpace: "nowrap" }}>
              suppression
            </TableCell>
            <TableCell
              align="right"
              sx={{
                ...MONO,
                ...CELL,
                fontWeight: enabled ? 700 : 400,
                color: enabled ? "primary.main" : "text.disabled",
                whiteSpace: "nowrap",
              }}
            >
              {enabled ? "on" : "off"}
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </Box>
  );
}

/** The weight tables — side by side on a wide surface, wrapping on
 *  a narrow one; the no-action admission rides beside them when the
 *  run's params carry the block. */
export function KernelWeights({
  families,
  kernel,
  secType,
  noAction,
  gateDimNote,
  triggerOf,
  historyTrigger,
  dimTrigger,
  positionNote,
}: KernelWeightsProps) {
  return (
    <Box sx={{ display: "flex", flexWrap: "wrap", alignItems: "flex-start", columnGap: 5, rowGap: 0.5 }}>
      <GateTable families={[...families]} kernel={kernel} gateDimNote={gateDimNote} triggerOf={triggerOf} />
      <HistoryTable kernel={kernel} historyTrigger={historyTrigger} />
      <ContinuousTable kernel={kernel} secType={secType} dimTrigger={dimTrigger} positionNote={positionNote} />
      {noAction && <NoActionTable noAction={noAction} />}
    </Box>
  );
}
