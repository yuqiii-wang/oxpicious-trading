/**
 * MA-Spread OHLC pivot SQL fragments — the long-format roof/floor lines
 * table pivoted to per-window columns for the chart's shared tooltip
 * metrics and the "ohlc" extras group.
 * Split out of the former monolithic mov-ave-spreads.ts.
 */

// analysis.mov_ave_spreads_roof_and_floor_lines (renamed 2026-10 from
// mov_ave_spreads_detail_ohlc) is LONG format — one row per
// (sec_type, code, date, period) with generic *_over_period columns. Every
// consumer pivots it in ONE prefetched CTE (one index range scan — the PK
// (code, sec_type, date, period) keeps a code's rows contiguous) and aliases
// the generic columns to the per-window names the API serves.
// Entries are [db_column, stem] pairs: most columns follow the
// `${stem}_over_period` naming; the change/days_since_last_high|low and
// rise/fall leg columns carry no `${stem}_over_period` stem pattern, so
// the db column is spelled out per stem.
export const OHLC_STEMS = [
  ["open_over_period", "open"],
  ["high_over_period", "high"],
  ["high_date_over_period", "high_date"],
  ["low_over_period", "low"],
  ["low_date_over_period", "low_date"],
  ["high_2nd_over_period", "high_2nd"],
  ["high_2nd_date_over_period", "high_2nd_date"],
  ["low_2nd_over_period", "low_2nd"],
  ["low_2nd_date_over_period", "low_2nd_date"],
  ["high_line_slope_over_period", "high_line_slope"],
  ["low_line_slope_over_period", "low_line_slope"],
  ["change_since_last_high", "change_since_last_high"],
  ["days_since_last_high", "days_since_last_high"],
  ["change_since_last_low", "change_since_last_low"],
  ["days_since_last_low", "days_since_last_low"],
  ["rise_over_period", "rise"],
  ["rise_slope_over_period", "rise_slope"],
  ["fall_over_period", "fall"],
  ["fall_slope_over_period", "fall_slope"],
] as const;

/** The anchor/slope stems the DEFAULT chart's shared tooltip pivot needs —
 *  the change/days-since-last-high/low and rise/fall leg columns load only
 *  with the "ohlc" extras group (they belong to the roof/floor readout,
 *  which the extras group feeds). */
export const OHLC_SHARED_STEMS = OHLC_STEMS.filter(
  ([, stem]) =>
    !stem.startsWith("change_since_last") &&
    !stem.startsWith("days_since_last") &&
    stem !== "rise" && stem !== "rise_slope" &&
    stem !== "fall" && stem !== "fall_slope",
);

/** Windows whose rolling OHLC the DEFAULT chart's shared tooltip metrics
 *  carry — the 4 windows a pair's ma_long can take (ma_long ∈ 20/60/120/252;
 *  the tooltip shows them on SMA pairs matching the window). */
export const OHLC_SHARED_PERIODS = [20, 60, 120, 252] as const;

/** The roof/floor windows the "ohlc" + "bands" extras groups load (the
 *  panel's Roof/Floor Trendlines row): 60…1260 — the 20d is NOT a
 *  roof/floor window (the shared tooltip block keeps its own 20d pivot
 *  for the Price/MA20 pair readout). */
export const ROOF_FLOOR_PERIODS = [60, 120, 252, 504, 756, 1260] as const;

/** WITH-CTE fragment fetching the requested codes' long-format OHLC rows in
 *  one range scan and pivoting them to `{stem}_{p}d` columns per date.
 *  `gapCte` inserts the read-time gap CTE between ohlc_raw and the pivot
 *  and pivots the gap columns too (`gap_low_{p}d` / `gap_high_{p}d` —
 *  close minus the period window's rolling MIN/MAX valid close; the
 *  Roof/Floor Gaps row's bottom gap plot) — the table stores no gap
 *  columns, the CTE derives them per (code, period) rows. */
export function ohlcPivotCteSql(
  periods: readonly number[],
  stems: readonly (readonly [string, string])[] = OHLC_STEMS,
  opts?: { gapCte?: boolean },
): string {
  const gapPivot = opts?.gapCte
    ? periods.flatMap((p) => [
        `MAX(o.gap_low_over_period_${p}d) FILTER (WHERE o.period = ${p}) AS gap_low_${p}d`,
        `MAX(o.gap_high_over_period_${p}d) FILTER (WHERE o.period = ${p}) AS gap_high_${p}d`,
      ])
    : [];
  const pivot = periods
    .flatMap((p) =>
      stems.map(
        ([db, stem]) =>
          `MAX(o.${db}) FILTER (WHERE o.period = ${p}) AS ${stem}_${p}d`,
      ),
    )
    .concat(gapPivot)
    .join(",\n        ");
  return `ohlc_raw AS MATERIALIZED (
      SELECT * FROM analysis.mov_ave_spreads_roof_and_floor_lines
      WHERE sec_type = $1
        AND code = ANY($2::text[])
    )${opts?.gapCte ? `,\n    ${ohlcGapCteSql(periods)}` : ""},
    ohlc AS MATERIALIZED (
      SELECT
        o.code,
        o.date,
        ${pivot}
      FROM ${opts?.gapCte ? "ohlc_ext" : "ohlc_raw"} o
      GROUP BY o.code, o.date
    )`;
}

/** The read-time GAP CTE: per (code, period) rows of ohlc_raw, one named
 *  window per period (ROWS frame — the last `period` rows INCLUDING
 *  today, the same whole-window close extremes the rise/fall legs
 *  measure), carrying `gap_low_over_period_{p}d` = close − rolling MIN
 *  close (≥ 0) and `gap_high_over_period_{p}d` = close − rolling MAX
 *  close (≤ 0) through to the pivot. PER-PERIOD column names — a generic
 *  name would repeat once per period on every row and the pivot's
 *  qualified reference goes ambiguous. Every partition computes every
 *  named window over its own (code, period) rows, so a window's value is
 *  identical across partitions on the same date — the pivot's
 *  `FILTER (WHERE period = p)` reads the semantically-correct row.
 *  Window frames cannot take a column offset, so each registry period
 *  spells its own `period-1 PRECEDING` frame; a frame-carrying named
 *  window is referenced WITHOUT parentheses (`OVER w60` — PG rejects
 *  `OVER (w60)` when the definition has a frame clause). */
export function ohlcGapCteSql(periods: readonly number[]): string {
  const windowDefs = periods
    .map((p) => `w${p} AS (PARTITION BY code, period ORDER BY date ROWS BETWEEN ${p - 1} PRECEDING AND CURRENT ROW)`)
    .join(",\n         ");
  const gapCols = periods
    .flatMap((p) => [
      `o.today_close - MIN(o.today_close) OVER w${p} AS gap_low_over_period_${p}d`,
      `o.today_close - MAX(o.today_close) OVER w${p} AS gap_high_over_period_${p}d`,
    ])
    .join(",\n      ");
  return `ohlc_ext AS MATERIALIZED (
      SELECT
        o.*,
        ${gapCols}
      FROM ohlc_raw o
      WINDOW ${windowDefs}
    )`;
}

/** Final-SELECT fragment reading the pivoted `ohlc` CTE columns, aliased
 *  under `prefix` ("sh_" for the chart's shared tooltip metrics, "" for the
 *  ohlc extras group's MovAveSpreadOhlcRow names). `gapSelect` appends the
 *  gap columns' select lines (the gapCte pivot block's outputs). */
export function ohlcPivotSelectSql(
  periods: readonly number[],
  prefix: string,
  stems: readonly (readonly [string, string])[] = OHLC_STEMS,
  opts?: { gapSelect?: boolean },
): string {
  const lines = periods.flatMap((p) =>
    stems.map(([, stem]) => `ohlc.${stem}_${p}d AS ${prefix}${stem}_${p}d`),
  );
  if (opts?.gapSelect) {
    lines.push(
      ...periods.flatMap((p) => [
        `ohlc.gap_low_${p}d AS ${prefix}gap_low_${p}d`,
        `ohlc.gap_high_${p}d AS ${prefix}gap_high_${p}d`,
      ]),
    );
  }
  return lines.join(",\n      ");
}
