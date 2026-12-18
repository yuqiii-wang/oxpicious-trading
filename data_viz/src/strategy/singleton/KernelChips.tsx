/**
 * KernelChips — the strategy page's KERNELS line: the displayed run's
 * convolution kernels as one chip each — the gate, the history, the
 * amplification and the three continuous kernel families (valuation /
 * risk / position — every dim a rule: a family chip names its live dims)
 * — built from the run's stored params by kernels.ts.
 *
 * A LIVE kernel (one that shapes the run's decisions) renders filled, an
 * inert one outlined — the page's own filled / outlined convention (the
 * debt Tenor row's) on the shared ChipRow chrome. Each chip tooltips what
 * its kernel reads and does; a history whose rows are projected legacy
 * rows says so.
 */
import { Chip, Tooltip } from "@mui/material";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import {
  CONTINUOUS_KERNEL_INFO,
  HISTORY_DESCRIPTORS,
  fmtHistoryCell,
  isParamsRecord,
  kernelChips,
  parseKernel,
  type HistoryDayView,
  type KernelChip,
} from "@/shared/components/kernel-weights/kernels";

/** A weight without trailing zeros ("0.75", "1.25"). */
const fmtWeight = (w: number): string => String(Number(w.toFixed(2)));

/** The no-action chip's tooltip — what the block consumes and the
 *  admission contract that decides what ships (the marks view's bars +
 *  the per-rule weights, verbatim). */
const NO_ACTION_INFO =
  "The custom family's ADMITTED no-action marks (the Signals Custom " +
  "page's NO BUY / NO SELL rules) suppress the marked side's own fires " +
  "that day — family-local same-side, before the gate blend. Admission " +
  "(whole in strategy/kernel/custom_no_action_marks): the rule valid on " +
  "this security · ≥ 10 measured marked days · the declined action's " +
  "measured blend ≤ −0.25%. A day both sides fully marked nets to no " +
  "signal. Each rule carries a weight (the admission stage's search): " +
  "0 = out of the pool, ≥ 1 = the fires drop, in between they scale by " +
  "1 − weight.";

/** The history chip's cells under each descriptor — "total — t-1{buy 1 ·
 *  sell 0.5} · t-3{buy 2}\nmax — t-2{sell 2}": the live cells grouped by
 *  the descriptor they read, registry order first. */
function historyCellsText(cells: readonly HistoryDayView[]): string {
  const names: string[] = [];
  for (const c of cells) {
    if (!names.includes(c.desc)) names.push(c.desc);
  }
  return names
    .map((desc) => `${desc} — ${cells.filter((c) => c.desc === desc).map(fmtHistoryCell).join(" · ")}`)
    .join("\n");
}

/** What one chip's kernel reads and does (its tooltip). */
function chipInfo(c: KernelChip): string {
  switch (c.key) {
    case "gate":
      return "EVENT kernel — the ONLY action source. gate = Σ g_d·sig_d[t] / Σ g_d over the gate's DIMS — the Short-Term Movs families, the individual custom rules' per-side dims (custom:<sub>:<side>) and the co-fire dims (compounding:<family>) the kernel's map names; a decision fires when |gate| ≥ the dust threshold (5). Each dim's weight ∈ 0 / 0.25 / 0.5 / 0.75 / 1 / 1.25 / 1.5 / 1.75 / 2.";
    case "history": {
      const head = "EVENT kernel — the DESCRIPTOR TENSOR (the lag days t-1..t-10 × the searched descriptors count / total / max × buy / sell): a lag day's readings measure the gate's families' signals on that bar per side — the signal count (count), the total confidence (total) and the strongest single signal's confidence (max) — each cell's weight saying how hard it counts. " +
        "Amplifies a fired gate when the recent BUY / SELL climate agrees with its side, is nullified when it disagrees; never acts alone.";
      if (!c.cells || c.cells.length === 0) return head;
      // The readings of the descriptors THIS kernel's live cells name — a
      // kernel trained before `any` / `mean` left the search still names them.
      const named = new Set(c.cells.map((cell) => cell.desc));
      const reads = HISTORY_DESCRIPTORS
        .filter((d) => named.has(d.name))
        .map((d) => `${d.name}: ${d.reads}`)
        .join("; ");
      return `${head}\nLive cells by descriptor — ${historyCellsText(c.cells)}\nReadings — ${reads}`;
    }
    case "amplify":
      return "How hard an AGREEING history amplifies a fired gate — conf = clip(gate + amplify·hist, ±100). Shapes nothing while the history is off.";
    default: {
      const info = CONTINUOUS_KERNEL_INFO[c.key];
      const head = `CONTINUOUS kernel family — reads ${info.reads} at today: ${info.direction}. It only SCALES a fired decision's confidence — never fires, never cancels, never flips a side.`;
      if (!c.dims || c.dims.length === 0) return head;
      // Every dim's WEIGHT — 0 included (a weight like every other kernel's,
      // never a word in its place).
      const dims = c.dims.map((d) => `${d.name} ${fmtWeight(d.weight)}`).join(" · ");
      return `${head}\nDims — ${dims}`;
    }
  }
}

export interface KernelChipsProps {
  /** The displayed run's stored params (its `kernel` block is read). */
  params: Record<string, unknown> | null;
  /** The strategy's signal families (the gate's columns). */
  families: readonly string[];
  /** The page's security type — names the default curve a run recorded
   *  before every dim became a rule (v8–v10) leaves to the scope. */
  secType?: string;
}

export function KernelChips({ params, families, secType }: KernelChipsProps) {
  const kernel = parseKernel(params?.kernel, secType);
  // The no-action consumption state (2026-12-16): the run's stored
  // `no_action` block beside the kernel — the custom family's ADMITTED
  // no-action marks suppress the marked side's own fires that day. The
  // chip renders ONLY when the run's params carry the block (every run
  // recorded since the feature does — the resolver writes the resolved
  // block into the persisted params): a run stored before it did not
  // consume the marks, so it renders no chip (its own era's semantics).
  const noAction = isParamsRecord(params?.no_action) ? params.no_action : null;
  const noActionOn = noAction != null && noAction.enabled !== false;
  const noActionChip = noAction != null && (
    <Tooltip title={NO_ACTION_INFO}>
      <Chip
        size="small"
        color={noActionOn ? "primary" : "default"}
        variant={noActionOn ? "filled" : "outlined"}
        label={`no-action ${noActionOn ? "on" : "off"}`}
      />
    </Tooltip>
  );
  if (kernel === null) {
    // A run stored before the kernel trainer carries the removed weight
    // matrix's comb block; anything else simply carries no kernel block.
    return (
      <ChipRow label="Kernels" chipSize="small">
        <Chip
          size="small"
          variant="outlined"
          label={isParamsRecord(params?.comb) ? "pre-kernel weight matrix" : "neutral · no kernel block"}
        />
        {noActionChip}
      </ChipRow>
    );
  }
  return (
    <ChipRow label="Kernels" chipSize="small">
      {kernelChips(kernel, families).map((c) => {
        const legacyNote = c.legacy
          ? " Legacy per-family rows, projected onto the total-confidence reading (buy = sell = the mean family weight) — retrain to store the tensor's cells."
          : "";
        return (
          <Tooltip key={c.key} title={chipInfo(c) + legacyNote}>
            <Chip
              size="small"
              color={c.live ? "primary" : "default"}
              variant={c.live ? "filled" : "outlined"}
              label={`${c.label} ${c.value}${c.legacy ? " (projected)" : ""}`}
            />
          </Tooltip>
        );
      })}
      {noActionChip}
    </ChipRow>
  );
}
