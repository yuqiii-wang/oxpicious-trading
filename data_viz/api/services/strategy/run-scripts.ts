/**
 * Run / Train strategy scripts — submits the Python backtest and the
 * weight-matrix trainer to the server-cluster STRATEGIST (strategy.* module
 * prefix → 127.0.0.1:8772) via the shared py-runner service and returns
 * at the cluster ACCEPT (2026-11-18 async submit — a 50-trial training
 * must not hold the HTTP request open for its whole runtime). No
 * process is spawned locally. The frontend calls these when the user
 * clicks "Run Strategy" / "Train Model"; the job's outcome travels
 * through GET /singleton/process-status (enriched per-tag registry
 * entry) and GET /singleton/process-result (outcome + log tail) under
 * the same process-id-tag.
 */
import { submitPythonModule, type SubmitScriptResult } from "../infra/py-runner.service.js";
import type { StrategySecType } from "../../../shared/types.js";
import {
  DEFAULT_FAULT_TOLERANCE,
  DEFAULT_STRATEGY_NAME,
  SOLO_TRAINERS,
} from "./_shared.js";

/** Result of submitting a strategy script (re-exported from py-runner
 *  service) — the accept receipt, not the process's outcome. */
export type RunStrategyResult = SubmitScriptResult;

/**
 * Run the backtest (`strategy.singleton_trading`) for one
 * (sec_type, code). The backtest script also computes + upserts risk metrics
 * internally (via `strategy._risks.compute_and_upsert_risks`), so no separate
 * risk command is needed.
 *
 * When `force` is true (default), passes `--force` to Python: the code's
 * live run is rebuilt in place (a changed config starts a new run). When
 * `force` is false, Python runs incrementally — only the missing / changed
 * dates of the live run are written (strategy/_common/incremental.py).
 *
 * `faultTolerance` defaults to the pinned 10% (see
 * `_shared.DEFAULT_FAULT_TOLERANCE`); >0 shifts BUY fills adversely
 * (engine stress), runs the two-pass stress annotation, and appends the
 * `_ft{N}` suffix to the RUN identity in strategy_identity. Config keys
 * (algo_configs / training_runs) stay ft-less.
 *
 * Returns at the cluster accept (accepted / already_running / refusal);
 * the frontend polls /singleton/process-status for the running state and
 * reloads from DB when the tag exits.
 */
export async function runStrategyScript(
  rawCode: string,
  rawSecType: string | undefined | null,
  serializedAlgo: string = DEFAULT_STRATEGY_NAME,
  faultTolerance: number = DEFAULT_FAULT_TOLERANCE,
  force: boolean = true,
  processIdTag?: string,
): Promise<RunStrategyResult> {
  const secType = (rawSecType as StrategySecType) ?? "index";
  const code = rawCode.trim();
  // serializedAlgo is either an algo name ("macd") or a serialized selection
  // ("macd,mov_rsi") — both are understood by Python's
  // _parse_algo_arg in strategy/singleton_trading/__main__.py.
  const args = ["--algo", serializedAlgo, "--sec-type", secType, "--codes", code];
  if (force) args.push("--force");
  if (faultTolerance && faultTolerance > 0) {
    // Clamp to the supported range (0-20) for safety.
    const ft = Math.max(0, Math.min(20, Number(faultTolerance) || 0));
    if (ft > 0) args.push("--fault-tolerance", String(ft));
  }
  return submitPythonModule("strategy.singleton_trading", args, {
    processIdTag:
      processIdTag?.trim() ||
      `singleton-run:${secType}:${code}:${serializedAlgo}:${faultTolerance}`,
  });
}

/**
 * Train Model — submit the kernel trainer
 * (`python -m strategy.factors_and_algos._kernel.train`) to the cluster
 * strategist.
 *
 * `serializedAlgo` must be a ≥2-family selection, e.g. "macd,mov_rsi"
 * (Python rejects a single family and oracle — the kernels combine
 * families, and a single family's flat replay saturates the confidence).
 * The trainer optimizes ONE param: the CONVOLUTION KERNELS over the
 * portfolio's signal families — one gate kernel at t (a weight per gate
 * dim: the family dims, the individual custom rules and the co-fire dims —
 * the custom family carries no netted dim since 2026-12-15), the history
 * descriptor tensor (lag days t-1..t-10 × the searched descriptors count /
 * total / max × buy / sell), the amplification factor (history
 * and dim weights 0 / 0.5 / 1 / 2;
 * the neutral kernel — naive gate, history off — is the production
 * default). Steps: baselines (gate-only naive / full-naive, training
 * Calmar) → coordinate sweeps → a test Calmar grade → the
 * train gate, where the winner must strictly beat the gate-only baseline
 * on the UNTOUCHED span. On a pass the trained row (the kernel block +
 * the fixed keys) is upserted into strategy.algo_configs under the
 * ft-less config name ("portfolio:…"), so the NEXT "Run Strategy" run
 * uses it at ANY fault tolerance; on a fail the current config stays.
 *
 * The trainer's FINAL STEP (2026-12-14, user-directed) is a real strategy
 * run through the code trend with the finished active model config params:
 * the Python trainer spawns `strategy.singleton_trading` with `--force` at
 * the pinned default fault tolerance for the same (algo, sec-type, codes)
 * — using the newly upserted trained kernels on a gate PASS, or the
 * retained active config on a gate FAIL — so a finished Train Model always
 * updates the code trend. One job covers train + final run under the train
 * tag; the UI's Refresh button after Train Model runs the separate
 * incremental strategy task (`force=false`).
 *
 * A SOLO mode (the oracle — `SOLO_TRAINERS`, the TS mirror of the
 * Python registry's `SOLO_ALGOS`) selected alone goes to ITS OWN trainer
 * instead: `strategy.factors_and_algos._oracle.train`, the exhaustive
 * replay of every model of the oracle's closed confidence space for the
 * highest PNL / return under the drawdown guard, gated on the test span
 * against the production default, then the same final run through the
 * code trend. The oracle's signals, model config and training never
 * touch the kernel trainer (2026-12-15, user-directed "do not mix
 * oracle with signals, nor with strategy singleton training, instead,
 * build a dedicated training for oracle only").
 */
export async function runTrainingScript(
  rawCode: string,
  rawSecType: string | undefined | null,
  serializedAlgo: string = DEFAULT_STRATEGY_NAME,
  processIdTag?: string,
): Promise<RunStrategyResult> {
  const secType = (rawSecType as StrategySecType) ?? "index";
  const code = rawCode.trim();
  // The FULL serialized selection goes to the trainer verbatim — the
  // comma list names the signal families the kernels are built over.
  // Python parses + validates the names.
  const args = [
    "--algo", serializedAlgo,
    "--sec-type", secType,
    "--codes", code,
  ];
  // A selection that is exactly one solo mode trains on its own
  // trainer; anything else (a solo mode riding beside a family is
  // rejected by Python's run parser) goes to the kernel trainer.
  const names = serializedAlgo.split(",").map((s) => s.trim()).filter(Boolean);
  const trainer = names.length === 1 ? SOLO_TRAINERS[names[0]] : undefined;
  return submitPythonModule(
    trainer ?? "strategy.factors_and_algos._kernel.train", args, {
      processIdTag:
        processIdTag?.trim() || `singleton-train:${secType}:${code}:${serializedAlgo}`,
    });
}
