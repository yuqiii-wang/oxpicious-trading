/**
 * DebtCurveSignalPanel — the Short-Term Tech page's DEBT branch: the
 * SHORT-TERM SIGNAL RULE run on ONE ChinaBond yield curve (2026-11-30,
 * user-directed "in analysis signals by short term to run signal rule
 * for one curve" + "implement the new rules for single debt curve" +
 * "the signal rules UI … should be a table of list buy and sell,
 * similarly implement history for date action" — the branch mirrors
 * the equity template's surfaces).
 *
 * THE RULE (the 2026-11-30 studies temp_scripts/
 * debt_curve_rules_study_2026-11-30.py + the LOOSEN study
 * temp_scripts/debt_curve_rules_loosen_study_2026-11-30.py, the
 * debt-only cards as single-curve states on the bond-image payoff):
 * BUY the bond while the yield sits OUT of its trailing-year LOW third
 * (range_pos_252 at or above 1/3 — the upper two-thirds of the range;
 * LOOSENED 2026-11-30, user-directed "the debt short term has too few
 * signal": the shipped 2/3 high-zone read fired 0.9 buy events / yr per
 * series — under even the hedge_pairs 1/yr floor — while the zone leg
 * carried the rule's whole edge; 1/3 fires 2.0 / yr at fwd60 +1.55% hit
 * 0.97, positive every year, worst year +0.86) OR while the session
 * sits inside a (252, 1) band-break HIGH streak (the Yield Streaks
 * card's episode — fwd60 +2.00% hit 0.97, positive every year); SELL
 * (the no-buy stance — never a short) otherwise: the year-LOW third is
 * the weakest holds. Both legs are OWN-history (the single curve
 * itself, no equity). The Wilder RSI(30)-of-the-yield top-2% state
 * (`recent_high_30`; the RSI(25) secondary rides the history table)
 * is the ENTRY SHARPENER gauge.
 *
 * THE DATA (2026-12-01): the rule's substrate rides the roof/floor
 * lines rows — analysis.debt_roof_floor_lines' period-invariant rule
 * columns (the former stand-alone movements table folded in there and
 * the Series history card died with it, user-directed) — so the panel
 * reads the ONE roof-floor fetch for everything: the rows (the lines
 * pivot: yield + rule columns + the read-time in-high-streak flag),
 * the est context (the 2026-12-01 recheck's graduated legs), and the
 * tenor axis (the roof-floor registry, this file's first fetch).
 *
 * THE 2026-12-01 RECHECK against the NEW roof/floor analysis (user-
 * directed "base on the new debt analysis, recheck analysis debt
 * signals and rewrite debt signal rules";
 * temp_scripts/debt_rule_rooffloor_study_2026-12-01.py): every
 * roof/floor TRIGGER leg measured subsumed or inferior — the 252d
 * consensus-roof state adds ZERO days to the zone (a yield at its 252d
 * roof is at the top of its trailing range by construction), the 60d
 * roof states dilute (fwd60 +1.548 → +1.526), and the floor-distance
 * rewrites / floor vetoes land within noise or worse — so the BUY
 * triggers are UNCHANGED. What the recheck graduated onto the surface
 * (both read through the roof-floor endpoint, index-aligned with the
 * rows):
 *   SELL — floor extreme   the yield at/below its est CONSENSUS floor
 *                          (median, 252d): fwd60 +0.52% hit 0.79, worst
 *                          year −0.28 — the study's ONLY negative-year
 *                          state; the no-buy extreme's structural
 *                          marker (the bond at its expensive extreme).
 *   SHARPENER — roof break the yield at/above its PRIOR session's est
 *                          consensus roof (median, 60d — the rf_break
 *                          roof contract on a yield): the 0→1 entries
 *                          read +1.10% fwd60 hit 0.88 (n=878).
 *
 * THE SURFACES (the equity template's shape, adapted to the rule):
 * the SIGNAL RULES table (the rule's BUY / SELL / SHARPEN rows —
 * trigger, params, the LIVE state per leg), the yield chart with the
 * rule's events marked through the shared signal-marker layer, and the
 * SIGNAL HISTORY table (ONE row per event DATE with its ACTION —
 * newest first; a row click grows that date's chart marker, a chart
 * marker click highlights the row — the equity panel's marker↔row
 * contract).
 *
 * The curve arrives from the nav's debt scope (the ChinaBond
 * yield-curve tree — L1 risk class → L2 curve family → the rating
 * curve); the TENOR rides the nav's Tenor next-level row (2026-12-01,
 * user-directed "move Tenor to classification nav debt scope as the
 * next level filter" — the panel's own chip row is gone; the page owns
 * the pick and passes it in).
 */
import { useMemo, useState } from "react";
import {
  Alert,
  Box,
  Chip,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import {
  STREAK_HIGH_ACCENT_COLOR,
  STREAK_LOW_ACCENT_COLOR,
} from "@/shared/charts/streakBands";
import { SignalActionChip } from "@/shared/components/signal-action";
import {
  fetchDebtRoofFloor,
  fetchDebtRoofFloorRegistry,
} from "@/lib/api-client";
import { fmtNum } from "@/lib/series";
import { DOWN_COLOR, UP_COLOR } from "@/theme/chart-palette";
import type { MovAveSpreadRoofFloorEstimateRow } from "@shared/types";
import type { DebtRoofFloorLinesRow } from "@shared/types";
import DebtSubChart from "../Debt/DebtSubChart";
import {
  buildCurveSignalOption,
  curveRuleEvents,
  RULE_RANGE_WINDOW,
  RULE_ZONE_THRESHOLD,
  ruleState,
  type CurveRuleEstContext,
} from "../Debt/chartOption/curveSignalOption";

/** A yield within this many bp of a trailing-year extreme reads as AT
 *  the extreme (the tenor row's context note — the rule's zone
 *  threshold). */
const AT_EXTREME_BP = 5;

/** Identity-stable memo input (a fresh [] per render dirties the memos). */
const NO_ROWS: DebtRoofFloorLinesRow[] = [];
const NO_RF_EST: MovAveSpreadRoofFloorEstimateRow[] = [];

/** One row of the SIGNAL RULES table — the rule's legs as structured
 *  rows (the equity rules panel's shape: trigger + params + measured
 *  evidence). */
interface CurveRuleRow {
  action: "buy" | "sell" | "sharpen";
  name: string;
  trigger: string;
  params: string;
  evidence: string;
  /** The leg's live state for the picked series (null = not readable). */
  on: boolean | null;
}

export default function DebtCurveSignalPanel({
  curve,
  tenor,
}: {
  curve: string;
  /** The picked tenor — the NAV's Tenor row owns the pick (the page
   *  passes it in); null falls back to the 10Y where published. */
  tenor?: string | null;
}) {
  const themeMode = useChartThemeMode();
  // The registry (the roof/floor stack's series axis): this curve's
  // published tenors + its display name — the nav's pick is the CURVE.
  const registry = useChartData(fetchDebtRoofFloorRegistry, []);
  const registryRows = useMemo(
    () => registry.data?.rows.filter((r) => r.curve === curve) ?? [],
    [registry.data, curve],
  );
  const curveName = registryRows[0]?.curve_name ?? curve;

  // ---- Tenor: the nav's pick (the curve's published tenors come off
  //      the same registry; the 10Y default where present). ----
  const tenors = useMemo(
    () => [...new Set(registryRows.map((r) => r.tenor))],
    [registryRows],
  );
  const effTenor = tenor ?? (tenors.includes("10y") ? "10y" : tenors[0]);
  // The registry has loaded AND publishes the effective tenor — the
  // roof-floor fetch waits for it (a typed/jumped curve with no rows
  // fetches nothing).
  const tenorReady = registryRows.some((r) => r.tenor === effTenor);

  // ---- The picked series' rows + est pivot — ONE roof-floor fetch: the
  //      lines pivot IS the rule's substrate (yield + the period-
  //      invariant rule columns + the read-time streak flag); the
  //      estimates ride the same date spine (length-mismatch disables
  //      the est legs rather than mis-reading them). ----
  const rf = useChartData(
    () =>
      tenorReady
        ? fetchDebtRoofFloor(curve, effTenor)
        : Promise.resolve(null),
    [curve, effTenor, tenorReady],
  );
  const rows = useMemo(() => rf.data?.lines ?? NO_ROWS, [rf.data]);
  const rfEst = useMemo(
    () =>
      rf.data != null && rf.data.estimates.length === rows.length
        ? rf.data.estimates
        : NO_RF_EST,
    [rf.data, rows.length],
  );
  /** The est context at one row index (null = the est legs stay off). */
  const estAt = useMemo(() => {
    if (rfEst.length === 0) {
      return () => undefined as CurveRuleEstContext | undefined;
    }
    return (i: number): CurveRuleEstContext | undefined => {
      const cur = rfEst[i];
      if (cur == null) return undefined;
      const prev = i > 0 ? rfEst[i - 1] : undefined;
      return {
        floorMedian252: cur.floor_median_252d ?? null,
        roofMedian60Prior: prev?.roof_median_60d ?? null,
      };
    };
  }, [rfEst]);

  // ---- The rule's surfaces ------------------------------------------------
  // The combined state per row + its events (the BUY entries / SELL
  // exits), the chart (with the selected event emphasized), and the
  // both-way selection: a history-row click grows that date's chart
  // marker; a chart marker click highlights the row (the equity
  // panel's marker↔row contract).
  const [selectedEventDate, setSelectedEventDate] = useState<string | null>(
    null,
  );
  const events = useMemo(() => curveRuleEvents(rows), [rows]);
  const eventByDate = useMemo(
    () => new Map(events.map((e) => [e.date, e])),
    [events],
  );
  const chart = useMemo(
    () => buildCurveSignalOption(rows, themeMode, selectedEventDate),
    [rows, themeMode, selectedEventDate],
  );

  // The RULES rows: the static definitions + the LIVE state off the
  // latest row (the picked series' current reading).
  const ruleRows = useMemo<CurveRuleRow[]>(() => {
    const i = rows.length - 1;
    const last = rows[i] ?? null;
    const st = last != null ? ruleState(last, estAt(i)) : null;
    const rsiOn =
      last?.recent_high_30 != null ? last.recent_high_30 === 1 : null;
    return [
      {
        action: "buy",
        name: "BUY — upper range zone",
        trigger: "the yield out of its trailing-year LOW third (the upper two-thirds)",
        params: `range_pos_252 ≥ ${Math.round(RULE_ZONE_THRESHOLD * 100)}% · window ${RULE_RANGE_WINDOW} obs`,
        evidence: "fwd20 +0.46% hit 0.87 · fwd60 +1.55% hit 0.97, worst year +0.86 — positive every year (recheck 2026-12-01; the 252d est-roof OR leg adds zero days — subsumed by the zone)",
        on: st ? st.zone : null,
      },
      {
        action: "buy",
        name: "BUY — band-break high streak",
        trigger: "the session inside a (252, 1) band-break HIGH streak episode",
        params: "period 252 · tightness 1% (debt_yield_streaks)",
        evidence: "fwd20 +0.61% hit 0.86 · fwd60 +2.00% hit 0.97 — positive every year",
        on: st ? st.streak : null,
      },
      {
        action: "sell",
        name: "SELL — state end",
        trigger: "the combined state's 1→0 edge — the no-buy stance (never a short)",
        params: "the year-LOW third / low streak = the weakest holds (fwd60 +0.90% vs the buy zone +1.55%)",
        evidence: "the sell side never ships as a short (the level-matrix finding)",
        on: st ? !st.buy : null,
      },
      {
        action: "sell",
        name: "SELL — floor extreme (no-buy marker)",
        trigger: "the yield at/below its est CONSENSUS floor — the bond at its expensive extreme (median method, 252d; analysis.debt_roof_floor_estimates)",
        params: "est floor median 252d · yield ≤ floor (same-day read)",
        evidence: "fwd60 +0.52% hit 0.79 · worst year −0.28 — the recheck's ONLY negative-year state; a stance marker, the state/events unchanged",
        on: st ? st.floorExtreme : null,
      },
      {
        action: "sharpen",
        name: "Sharpener — RSI(30) top-2%",
        trigger: "Wilder RSI(30) of the yield ≥ its shifted-252-row top-2% bar (the RSI(25) secondary rides the history table)",
        params: "window 30 · tail 2% · rank 252 (min 120)",
        evidence: "the 60-horizon confirmation (+1.16% fwd60) — early at 20; entry gauge only",
        on: rsiOn,
      },
      {
        action: "sharpen",
        name: "Sharpener — est-roof break",
        trigger: "the yield at/above its PRIOR session's est consensus roof (median method, 60d — the rf_break roof contract on a yield)",
        params: "est roof median 60d · prior level · yield ≥ roof",
        evidence: "the 0→1 entries +1.10% fwd60 hit 0.88 (n=878) — the recheck's strongest frequent leg; entry gauge only",
        on: st ? st.roofBreak : null,
      },
    ];
  }, [rows, estAt]);

  const error = rf.error
    ? `Failed to load the curve's signal rows: ${rf.error}`
    : null;

  // The chart's in-grid click: resolve the dataIndex to its date, and
  // select it only when that date carries a rule event (the equity
  // panel's rule).
  const handleChartClick = (dataIndex: number | undefined) => {
    if (typeof dataIndex !== "number") return;
    const date = rows[dataIndex]?.date;
    if (date == null || !eventByDate.has(date)) return;
    setSelectedEventDate((cur) => (cur === date ? null : date));
  };

  // The tenor row's structural extreme note (the 2026-12-01 recheck's
  // est readings, beside the trailing-year zone notes).
  const lastIdx = rows.length - 1;
  const lastRow = rows[lastIdx] ?? null;
  const lastSt =
    lastRow != null ? ruleState(lastRow, estAt(lastIdx)) : null;

  return (
    <Box>
      {/* ---- The SIGNAL RULES table (the BUY / SELL / SHARPEN rows — the
          equity rules panel's shape: trigger + params + measured
          evidence + the live state; the stance readout lives in the Now
          column and the chart note) ---- */}
      <Paper variant="outlined" sx={{ px: 1.5, py: 1, mb: 2 }}>
        <Typography variant="subtitle2" sx={{ mb: 0.5 }}>
          Signal rules — the curve rule
        </Typography>
        <TableContainer>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 700 }}>Action</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Rule</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Trigger</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Params</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Evidence</TableCell>
                <TableCell sx={{ fontWeight: 700 }} align="right">Now</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {ruleRows.map((r) => (
                <TableRow key={r.name}>
                  <TableCell>
                    {r.action === "sharpen" ? (
                      <Chip label="SHARPEN" size="small" variant="outlined"
                        sx={{ fontSize: "0.65rem", height: 20, color: "text.secondary" }} />
                    ) : (
                      <SignalActionChip action={r.action} size="small" />
                    )}
                  </TableCell>
                  <TableCell sx={{ fontSize: "0.72rem", fontWeight: 600 }}>{r.name}</TableCell>
                  <TableCell sx={{ fontSize: "0.7rem" }}>{r.trigger}</TableCell>
                  <TableCell sx={{ fontSize: "0.7rem", color: "text.secondary" }}>{r.params}</TableCell>
                  <TableCell sx={{ fontSize: "0.7rem", color: "text.secondary" }}>{r.evidence}</TableCell>
                  <TableCell align="right">
                    {r.on == null ? (
                      <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.65rem" }}>—</Typography>
                    ) : (
                      <Typography variant="caption" sx={{ fontSize: "0.65rem", fontWeight: 700, color: r.on ? UP_COLOR : DOWN_COLOR }}>
                        {r.on ? "ON" : "off"}
                      </Typography>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      </Paper>

      {/* ---- The nav Tenor row's structural-extreme readout (the
          2026-12-01 recheck's est readings, beside the trailing-year
          zone notes — the tenor chips themselves live in the NAV) ---- */}
      {(() => {
        const last = lastRow;
        if (last == null || lastSt == null) return null;
        const notes: Array<{ text: string; color: string }> = [];
        if (lastSt.roofBreak) {
          notes.push({ text: "AT the est roof", color: STREAK_HIGH_ACCENT_COLOR });
        }
        if (lastSt.floorExtreme) {
          notes.push({ text: "BELOW the est floor", color: STREAK_LOW_ACCENT_COLOR });
        }
        if (last.dist_high_252_bp != null && last.dist_high_252_bp <= AT_EXTREME_BP) {
          notes.push({ text: "AT the year-high zone", color: STREAK_HIGH_ACCENT_COLOR });
        }
        if (last.dist_low_252_bp != null && last.dist_low_252_bp <= AT_EXTREME_BP) {
          notes.push({ text: "AT the year-low zone", color: STREAK_LOW_ACCENT_COLOR });
        }
        if (notes.length === 0) return null;
        return (
          <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mb: 1 }}>
            {notes.map((n) => (
              <Typography
                key={n.text}
                variant="caption"
                component="span"
                sx={{ fontSize: "0.7rem", fontWeight: 700, color: n.color }}
              >
                {n.text}
              </Typography>
            ))}
          </Box>
        );
      })()}

      <DebtSubChart
        caption="Short-term signal rule — upper zone / high streak buy"
        note={
          chart != null
            ? `${curveName} yield vs its trailing-${RULE_RANGE_WINDOW}-observation band · the buy = the state's entry (zone ≥ ${Math.round(RULE_ZONE_THRESHOLD * 100)}% or a high streak), the sell = its end · est legs: below-floor extreme + prior-session roof break (recheck 2026-12-01)${selectedEventDate != null ? ` · selected ${selectedEventDate}` : ""}`
          : "loading the curve's rows…"
        }
        option={chart?.option ?? null}
        loading={rf.loading || registry.loading}
        error={error}
        emptyText={
          !rf.loading && !error && tenors.length === 0
            ? `No roof/floor rows for ${curveName} — run python -m analysis.debt_analytics to build analysis.debt_roof_floor_lines`
            : rows.length === 0
              ? "No rows for this tenor"
              : undefined
        }
        height={420}
        aiAskTitle="Debt — short-term signal rule"
        aiAskSpec={null}
        onEvents={{
          click: (params: unknown) => {
            const idx = (params as { dataIndex?: number }).dataIndex;
            handleChartClick(idx);
          },
        }}
      />

      {/* ---- The SIGNAL HISTORY table — ONE row per event DATE with its
          ACTION (newest first; a row click grows that date's chart
          marker, a chart marker click highlights the row) ---- */}
      <Paper variant="outlined" sx={{ px: 1.5, py: 1, mt: 2 }}>
        <Typography variant="subtitle2" sx={{ mb: 0.5 }}>
          Signal history — date · action
        </Typography>
        {events.length === 0 ? (
          <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem" }}>
            no rule events on record for this series
          </Typography>
        ) : (
          <TableContainer sx={{ maxHeight: 320 }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell sx={{ fontWeight: 700 }}>Action</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Date</TableCell>
                  <TableCell sx={{ fontWeight: 700 }} align="right">Yield %</TableCell>
                  <TableCell sx={{ fontWeight: 700 }} align="right">Year pos</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Legs</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>RSI(30) / bar</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>RSI(25) / bar</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {[...rows]
                  .reverse()
                  .filter((r) => eventByDate.has(r.date))
                  .map((r) => {
                    const ev = eventByDate.get(r.date)!;
                    const i = rows.findIndex((x) => x.date === r.date);
                    const st = ruleState(r, estAt(i));
                    const sel = selectedEventDate === r.date;
                    return (
                      <TableRow
                        key={r.date}
                        onClick={() =>
                          setSelectedEventDate((cur) => (cur === r.date ? null : r.date))}
                        sx={{
                          cursor: "pointer",
                          ...(sel ? { bgcolor: "action.selected" } : {}),
                        }}
                      >
                        <TableCell>
                          <SignalActionChip action={ev.action} size="small" />
                        </TableCell>
                        <TableCell sx={{ fontSize: "0.72rem" }}>{r.date}</TableCell>
                        <TableCell align="right" sx={{ fontSize: "0.72rem" }}>
                          {fmtNum(r.yield_pct, 3)}
                        </TableCell>
                        <TableCell align="right" sx={{ fontSize: "0.72rem" }}>
                          {r.range_pos_252 != null ? fmtNum(r.range_pos_252, 2) : "—"}
                        </TableCell>
                        <TableCell sx={{ fontSize: "0.68rem" }}>
                          <Typography
                            variant="caption"
                            component="span"
                            sx={{
                              fontSize: "0.68rem",
                              fontWeight: 700,
                              color: st.zone ? STREAK_HIGH_ACCENT_COLOR : "text.secondary",
                            }}
                          >
                            {st.zone ? "zone" : "—"}
                          </Typography>
                          {" · "}
                          <Typography
                            variant="caption"
                            component="span"
                            sx={{
                              fontSize: "0.68rem",
                              fontWeight: 700,
                              color: st.streak ? STREAK_HIGH_ACCENT_COLOR : "text.secondary",
                            }}
                          >
                            {st.streak ? "streak" : "—"}
                          </Typography>
                          {st.floorExtreme && (
                            <>
                              {" · "}
                              <Typography
                                variant="caption"
                                component="span"
                                sx={{
                                  fontSize: "0.68rem",
                                  fontWeight: 700,
                                  color: STREAK_LOW_ACCENT_COLOR,
                                }}
                              >
                                below-floor
                              </Typography>
                            </>
                          )}
                        </TableCell>
                        <TableCell sx={{ fontSize: "0.7rem", color: "text.secondary" }}>
                          {`${fmtNum(r.yrsi_30 ?? 0, 2)} / ${fmtNum(r.yrsi_bar_30 ?? 0, 2)}`}
                        </TableCell>
                        <TableCell sx={{ fontSize: "0.7rem", color: "text.secondary" }}>
                          {`${fmtNum(r.yrsi_25 ?? 0, 2)} / ${fmtNum(r.yrsi_bar_25 ?? 0, 2)}`}
                        </TableCell>
                      </TableRow>
                    );
                  })}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>
      {error && (
        <Alert severity="error" variant="filled" sx={{ mt: 1 }}>
          {error}
        </Alert>
      )}
    </Box>
  );
}
