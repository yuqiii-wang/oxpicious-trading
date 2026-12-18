/**
 * The Strategy → Forecast service — the σ-ladder scenario register's
 * read + run.
 *
 * GET side: strategy.forecast_next_day rows (labels decoded SQL-side
 * through static.label_dim), bounded to one code / one anchor or the
 * LATEST anchor per code — the page's default view.
 *
 * RUN side: submits `python -m strategy.forecast_next_day` to the
 * server-cluster STRATEGIST (strategy.* module prefix → 127.0.0.1:8772)
 * via the shared py-runner service — no local spawn; resolves at the
 * cluster accept, the outcome is polled via the shared
 * /singleton/process-status + /singleton/process-result endpoints
 * under the same process-id-tag (the Run Strategy / Train Model
 * pattern).
 */
import { querySqlView, sqlFrag } from "../../lib/sql-views.js";
import { labelDecodeSql, LABEL_CODE } from "../infra/label-codes.js";
import {
  submitPythonModule,
  type SubmitScriptResult,
} from "../infra/py-runner.service.js";
import type {
  ForecastNextDayResponse,
  ForecastNextDayRow,
  StrategySecType,
} from "../../../shared/types.js";

// The SELECT lives in the sql view
// strategy/forecast/forecast.

/** sec_type → stats identity table that carries (code, date, name) —
 *  the display-name lookup's per-sec source (the trading-signals
 *  service's same map). */
const IDENTITY_TABLE: Record<string, string> = {
  index: "stats.index_identity",
  etf: "stats.etf_identity",
  stock: "stats.stock_identity",
  industry: "stats.industry_identity",
};

/**
 * Fetch the forecast register rows for one sec_type — one code's
 * ladder when `code` is given, else every code's latest anchor.
 * `watchedOnly` = the Watch List Selected mode (only strategy.watch_list
 * codes come back; the flag rides every row either way).
 */
export async function fetchForecast(
  secType: StrategySecType,
  code: string | null,
  anchorDate: string | null,
  watchedOnly: boolean | null = null,
): Promise<ForecastNextDayResponse> {
  // the stored vocabularies are SMALLINT label codes — decode SQL-side
  // through static.label_dim (never CASE), the filter carries the code
  const commonArgs = {
    direction_decode: sqlFrag(
      labelDecodeSql("forecast_direction", "f.direction")),
    signal_type_decode: sqlFrag(
      labelDecodeSql("signal_type", "f.signal_type")),
    sub_type_decode: sqlFrag(
      labelDecodeSql("signal_sub_type", "f.signal_sub_type")),
    action_decode: sqlFrag(labelDecodeSql("action", "f.action")),
    kernel_state_decode: sqlFrag(
      labelDecodeSql("kernel_state", "f.kernel_state")),
    trend_decode: sqlFrag(labelDecodeSql("trend", "f.trend_state")),
    regime_decode: sqlFrag(labelDecodeSql("regime", "f.regime_state")),
    sec_type: sqlFrag(String(LABEL_CODE.sec_type[secType])),
    code,
    anchor_date: anchorDate,
    watch_sec_type: secType,
    watched_only: watchedOnly,
  };
  const rows = secType === "debt"
    ? await querySqlView<ForecastNextDayRow>(
        "strategy/forecast/forecast_debt",
        commonArgs,
      )
    : await querySqlView<ForecastNextDayRow>(
        "strategy/forecast/forecast",
        {
          ...commonArgs,
          identity_table: sqlFrag(IDENTITY_TABLE[secType]),
        },
      );
  return {
    sec_type: secType,
    code,
    anchor_date: anchorDate,
    rows,
  };
}

/**
 * Run Forecast — submit the forecast pipeline
 * (`python -m strategy.forecast_next_day`) to the cluster strategist.
 * `scope = "watch"` passes `--codes watch` (the user-curated watch list,
 * strategy.watch_list — the Forecast page's Selected watch mode);
 * `scope = "all"` is the full-universe pass (index: every code; stock:
 * curated important stocks — `--codes important`).
 */
export async function runForecastScript(
  secType: StrategySecType,
  processIdTag?: string,
  scope: "all" | "watch" = "all",
): Promise<SubmitScriptResult> {
  const args = ["--sec-type", secType];
  if (scope === "watch") {
    args.push("--codes", "watch");
  } else if (secType === "stock") {
    args.push("--codes", "important");
  }
  return submitPythonModule(
    "strategy.forecast_next_day",
    args,
    {
      processIdTag:
        processIdTag?.trim() || `forecast-run:${secType}`,
    },
  );
}
