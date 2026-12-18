/**
 * TrainLogsWalkForward — the WALK-FORWARD run's record under the Training
 * Logs' Grade panel: the plan as chips, one row per fold, and the
 * incremental engine's tally as chips. Data only — the semantics ride the
 * column headers' InfoMarks and here.
 *
 * THE PROTOCOL (2026-12-16, user-directed "only 4 future steps by a
 * stride of 60d, a total of 240d, for the lookback implement a min of 5
 * years, then extend to a max 8 years, earlier than 8 years can just
 * forget the data"): the test blocks are the LAST 4 x 60 trading rows of
 * the date axis. Fold 0 trains on the code's trailing lookback before
 * the first block (at least 1260 rows — the 5-year minimum; at most 2016
 * rows — the 8-year maximum; earlier rows forgotten) — folds 1..K take
 * the previous fold's winner re-swept on the rows its window gained.
 * The last fold trains through the latest bar: no test block — its
 * kernel is the one that would ship. (The protocol's first cut the same
 * day walked every 60 rows from a fixed 5-year burn-in with an
 * expanding window — runs recorded before the reshape carry the
 * burn-in-shaped plan, the chips render it as it was.)
 *
 * THE RECORD. Trading starts at the first boundary: the test record is
 * ONE book from a flat start there through the latest bar with the
 * kernel swapped every block. A fold's TEST PNL is that book's level
 * change over the block its kernel decided (the gate-only baseline's own
 * PnL beside it — the untrained equal-weight blend on the same rows);
 * the TEST LEVEL is the book's cumulative level at the block's end. A
 * fold's TRAINING columns are its own training grade (the lookback
 * window it fitted on) — every fold a different span, `train_start` →
 * `trained_through` (the start date recorded since 2026-12-17). THE
 * ALPHA/BETA GRADING (2026-12-16, user-directed "find the gap of the
 * curve t+1 to t+60, then it is the baseline, then alpha means extra
 * profit from the fluctuation"): each block also carries BETA — the
 * underlying's own buy-and-hold gap over the block (the market chords) —
 * and ALPHA = test PnL − beta (positive in a falling block = pure
 * avoidance, its ceiling |beta| the flat book); the fold grades and the
 * walk grade are the α Calmar (alpha PnL over the strategy's real
 * drawdown).
 *
 * SIMPLIFIED TABLE (2026-12-17, user-directed "in grading, simplify the
 * evaluation table"): the fold's per-search bookkeeping (evals,
 * committed moves, coordinates moved) left the table — the aggregate
 * rides the tally chips below and every fold's full counts stay in the
 * run's log replay; the table keeps what the GRADE reads.
 *
 * THE TALLY. Only the incremental is computed: the signals are packed
 * once for the whole walk; a kernel's confidence column is blended once
 * and read by every fold (a COLUMN REUSE); a kernel graded again at a
 * later fold enters with the engine state it left and computes only its
 * new rows (an EXTENSION — a kernel never graded before, or a fold whose
 * window slid past the 8-year cap, runs from its span's first row); one
 * coordinate's alternatives run in one batched numba call. The reuse
 * tracks the kernel's stability: a fold whose winner moved on many
 * coordinates has a whole new neighbourhood to grade.
 *
 * Python truth mirrored: train/__main__._fold_record / _walk_grade
 * (report.walkforward) and train/walkforward.py.
 */
import { Box, Chip, Tooltip, Typography } from "@mui/material";
import type { WalkForwardBlock, WalkForwardFold } from "@/lib/api-client";
import ExpandedTable, { type ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import { fmtNum, fmtPct, fmtTrainWindow } from "@/shared/components/kernel-weights/kernels";

const CHIP_SX = { height: 20, "& .MuiChip-label": { px: 0.75, fontSize: 11 } } as const;

/** "—" for a missing number, a signed 3-dp value otherwise. */
function signed(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return `${v >= 0 ? "+" : ""}${fmtNum(v)}`;
}

const COUNT = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : String(v);

/** The block ALPHA/BETA summary chip (report.walkforward.alpha — the
 *  alpha/beta grading; absent on runs recorded before it). */
function alphaChip(walk: WalkForwardBlock): string | null {
  const a = walk.alpha;
  if (!a || a.n_blocks === 0) return null;
  const hit = a.hit_rate != null ? `${Math.round(a.hit_rate * 100)}%` : "–";
  return `α hit ${hit} of ${a.n_blocks} · mean ${signed(a.mean_alpha)}`
    + ` (↓ ${signed(a.mean_alpha_down)} / ↑ ${signed(a.mean_alpha_up)})`;
}

/** The folds table's columns (report.walkforward.folds). */
const walkFoldColumns: ExpandedTableColumn<WalkForwardFold>[] = [
  { key: "fold", label: "Fold", align: "right", width: 52, render: (r) => String(r.fold),
    info: "0 = the first fold (its training lookback window before the first test block). Each later fold adds one test block to its training span." },
  { key: "window", label: "Training window", width: 200,
    render: (r) => fmtTrainWindow(r),
    info: "The span the fold fitted on: start → through — its trailing lookback (≥ 5 years, ≤ 8 years) before the test block, the earliest active code's window start on the date axis. The start date is recorded since 2026-12-17; earlier runs show the through date only." },
  { key: "block", label: "Test block", width: 196,
    render: (r) => r.test_start ? `${r.test_start} → ${r.test_end ?? ""}` : "— ships",
    info: "The rows this fold's kernel decided without having seen them (the stride, 60 trading rows; the whole walk covers the last 240).\n— ships: the last fold trains through the latest bar; its kernel is the one that would ship." },
  { key: "train_calmar", label: "Training Calmar", align: "right",
    render: (r) => fmtNum(r.train?.calmar),
    info: "The fold's training grade: alpha over the market chords ÷ worst peak-to-trough loss on the lookback window it trained on." },
  { key: "train_ann", label: "Training ann. page / capital", align: "right", width: 150,
    render: (r) => `${fmtPct(r.train?.ann_return)} / ${fmtPct(r.train?.ann_return_capital)}`,
    info: "The training PnL annualized on the one-lot notional of 100 (the strategy page's metric) and on the peak capital deployed." },
  { key: "test_pnl", label: "Test PnL", align: "right", render: (r) => signed(r.test_pnl),
    info: "The test book's level change over the fold's test block — the test book starts flat at the first boundary and runs through the latest bar with the kernel swapped every block." },
  { key: "test_pnl_baseline", label: "Baseline PnL", align: "right", render: (r) => signed(r.test_pnl_baseline),
    info: "The gate-only baseline's (the untrained equal-weight blend) level change over the same block." },
  { key: "test_beta", label: "Beta (market)", align: "right", render: (r) => signed(r.test_beta),
    info: "The market chords' PnL over the block — the underlying's buy-and-hold gap t+1..t+60, what any holder gets for free (the alpha/beta grading's beta; absent on runs recorded before it)." },
  { key: "test_alpha", label: "Alpha", align: "right", render: (r) => signed(r.test_alpha),
    info: "Test PnL − beta: the extra profit from trading the fluctuation over the block. Positive in a falling block = pure avoidance (its ceiling |beta| is the flat book — 'alpha at zero is already the biggest win'); positive in a rising block = capture above holding." },
  { key: "test_level", label: "Test level", align: "right", render: (r) => fmtNum(r.test_level),
    info: "The test book's cumulative level at the block's end." },
];

interface TallyChip { label: string; info: string }

/** The incremental engine's tally (report.walkforward.incremental). */
function tallyChips(walk: WalkForwardBlock): TallyChip[] {
  const inc = (walk.incremental ?? {}) as Record<string, number | undefined>;
  const computed = Number(inc.rows_computed ?? 0);
  const full = Number(inc.rows_full_recompute ?? 0);
  const ratio = full > 0 ? ` (${Math.round((computed / full) * 100)}% of a from-scratch recompute)` : "";
  return [
    { label: `${COUNT(walk.n_evals_total)} trials · ${COUNT(inc.evaluations)} kernel-fold grades`, info: "Trials over every fold's search; the kernel-fold grades are the candidates that reached the engine (a kernel graded again at the same fold is a dictionary hit)." },
    { label: `dictionary hits ${COUNT(inc.bundle_hits)}`, info: "The same kernel graded twice at the same fold — returned from the memo, nothing recomputed." },
    { label: `blends ${COUNT(inc.blend_calls)} · column reuses ${COUNT(inc.column_hits)}`, info: "A kernel's confidence column is blended once over the whole series (the blend is causal); every later fold of the same kernel reuses it." },
    { label: `extensions ${COUNT(inc.extensions)} · fresh ${COUNT(inc.fresh)}`, info: "An extension enters with the engine state the kernel left at an earlier boundary and computes only its new rows (bit-identical to a run from the span's first row — the parity suite). A kernel never graded before, or a fold whose lookback window slid past the 8-year cap, runs fresh from its span's first row; a fold whose winner moved on many coordinates has a whole new neighbourhood." },
    { label: `engine rows ${computed.toLocaleString()}${ratio}`, info: "Rows the engine processed across every grade, against what grading every candidate from its span's first row would process." },
  ];
}

/** The walk-forward record: the plan's chips, the folds table (20 rows a
 *  page), the incremental tally's chips. The plan chips carry their own
 *  era's shape — the windowed plan (min/max lookback) since the
 *  2026-12-16 reshape, the burn-in plan on runs recorded before it. */
export function WalkForwardFolds({ walk }: { walk: WalkForwardBlock }) {
  const plan = walk.plan ?? {};
  const cfg = walk.cfg ?? {};
  const halfLife = cfg.half_life_rows ?? null;
  const shares = walk.weight_shares ?? null;
  const windowed = plan.min_lookback_rows != null;
  const chips = [
    `${plan.n_folds ?? "–"} blocks`,
    ...(windowed
      ? [`lookback ≥ ${plan.min_lookback_rows} / ≤ ${plan.max_lookback_rows} rows`,
         `test span ${plan.test_span_rows ?? ((plan.n_folds ?? 0) * (plan.block_rows ?? 0))} rows`]
      : [`burn-in ${plan.burnin_rows ?? "–"} rows`]),
    `block ${plan.block_rows ?? "–"} rows`,
    `half-life ${halfLife ?? "none"} rows`,
    ...(shares ? [`training weight ${fmtPct(shares.training, 1)}`] : []),
    ...(plan.first_test ? [`first block ${plan.first_test}`] : []),
    ...(alphaChip(walk) ? [alphaChip(walk)!] : []),
  ];
  const tally = tallyChips(walk);
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.75, minWidth: 0 }}>
      <Box sx={{ display: "flex", gap: 0.5, flexWrap: "wrap" }}>
        {chips.map((c) => (
          <Chip key={c} size="small" variant="outlined" color="primary" label={c} sx={CHIP_SX} />
        ))}
      </Box>
      <ExpandedTable<WalkForwardFold>
        columns={walkFoldColumns}
        rows={walk.folds ?? []}
        rowKey={(r) => String(r.fold)}
        paginated
        defaultRowsPerPage={20}
        rowsPerPageOptions={[10, 20, 50]}
        cellPx={0.6}
      />
      <Typography variant="caption" color="text.secondary">Incremental engine</Typography>
      <Box sx={{ display: "flex", gap: 0.5, flexWrap: "wrap" }}>
        {tally.map((c) => (
          <Tooltip key={c.label} title={c.info} arrow placement="top">
            <Chip size="small" variant="outlined" label={c.label} sx={CHIP_SX} />
          </Tooltip>
        ))}
      </Box>
    </Box>
  );
}
