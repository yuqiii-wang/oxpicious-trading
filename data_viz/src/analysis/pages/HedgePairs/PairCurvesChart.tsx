/**
 * PairCurvesChart — the Hedge Pairs page's UPPER plot: the PAIR
 * PORTFOLIO chart — the pair's two industries' composite close curves
 * (mean_close, pool_size="all") on two separate y-axes in one grid
 * (the MA-Spread dual-axis style — see pairCurvesOption.ts), PLUS an
 * optional broad-market benchmark overlay (close rebased to 100 at its
 * own first close — the composites' base semantics — so it rides the
 * LEFT axis as a dashed reference curve), and the portfolio's
 * signal-history events as buy ▲ / sell ▼ / wait ◆ markers on BOTH
 * legs at the event date (the vol-index in-signal precedent).
 *
 * Fetches each side's aggregation through the shared
 * /api/analysis/market-beta/chart endpoint (parallel multi-fetch,
 * so a custom effect rather than useChartData) and plots the pool "all"
 * mean_close series per industry.
 *
 * The benchmark overlay is self-contained: the dropdown (MUI Autocomplete,
 * the same broad-market list the Benchmark Attribution + Hypes & Drains
 * dropdowns use — fetchIndustryAttributionBenchmarks) sits above the plot
 * as BaseChart children; the picked code's close series comes from
 * /api/analysis/industry-attribution/benchmark-price. A failed benchmark
 * fetch is non-fatal — the pair curves render without the overlay.
 * INDUSTRY mode only — the DEBT mode draws the pair's TWO curves only
 * (2026-11-29, user-directed "only keep two curve, one Benchmark one
 * debt, remove others"): the picked flagship index + the yield leg; the
 * benchmark overlay is not fetched or drawn and its dropdown is hidden.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Autocomplete,
  Box,
  TextField,
  Typography,
} from "@mui/material";
import type { ECharts } from "echarts";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import {
  fetchBenchmarkPriceChart,
  fetchDebtCurveSeries,
  fetchIndustryAttributionBenchmarks,
  fetchMarketBetaChart,
} from "@/lib/api-client";
import type { IndustryAttributionBenchmarkEntry } from "@shared/types";
import { INSIGHT_PAGES, useAiAskAddon, type AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";
import {
  debtYieldLeg,
  type HpDebtYieldLeg,
} from "./debtScope";
import {
  buildPairCurvesOption,
  NO_PAIR_SIGNAL_EVENTS,
  type PairCurveSeries,
  type PairSignalEvent,
} from "./pairCurvesOption";

/** The chart's scope: "industry" (default) — both legs' composite closes
 *  rebased to 100 on the shared LEFT axis plus the broad-market benchmark
 *  overlay (dashed) with its dropdown; "debt" (2026-11-29) — the pair's
 *  TWO curves only (user-directed "only keep two curve, one Benchmark one
 *  debt, remove others"): leg A is an INDEX close (rebased to 100, LEFT)
 *  and leg B the YIELD leg's LEVEL (%, its own RIGHT axis — the ChinaBond
 *  curve at a tenor or a credit curve, picked in the nav's Yield-leg
 *  row); no benchmark overlay (not fetched, not drawn, dropdown hidden).
 *  The signal markers are unchanged. (2026-11-30 rename: was `mode` /
 *  PairCurvesMode.) */
export type PairCurvesScope = "industry" | "debt";

/** The debt-mode chart's layout options — the yield leg on its own right
 *  axis (a level in %, not a rebased close), its tenor + curve word on
 *  the axis name and the title. */
const debtCurvesOptions = (leg: HpDebtYieldLeg) => ({
  bAxis: "right" as const,
  bAxisName: `${leg.tenor.toUpperCase()} ${leg.word} yield (%)`,
  title: `Debt Pair — index curve × ${leg.word} ${leg.tenor.toUpperCase()}`,
});

export interface PairIndustryRef {
  code: string;
  label: string;
}

interface Props extends BaseChartProps {
  /** The subject industry (left axis) — null until the pair has two picks. */
  industryA: PairIndustryRef | null;
  /** The benchmark industry (right axis) — null until the pair has two picks. */
  industryB: PairIndustryRef | null;
  /** The chart scope (see PairCurvesScope). Default "industry". */
  scope?: PairCurvesScope;
  /** The DEBT scope's picked YIELD leg (debt scope only) — the curve +
   *  tenor the right-axis level fetches (GET /api/analysis/debt/
   *  yield-curve); the page owns it — picked in the nav's Yield-leg row
   *  (the pair id follows the pick). */
  debtLeg?: HpDebtYieldLeg;
  /** The pair portfolio's signal-history events (the replayed
   *  hedge_pairs record) drawn as action markers on both legs; default
   *  = none (the identity-stable module constant). */
  signalEvents?: readonly PairSignalEvent[];
  /** The CLICKED portfolio history row's key — that event's markers
   *  draw with the shared selected-event emphasis (grow + glow);
   *  null = nothing selected. */
  selectedEventKey?: string | null;
}

/** Extract the pool-"all" composite close series from a chart response,
 *  REBASED to 100 at the industry's own first non-null close — all
 *  three curves (both legs + the benchmark overlay) share the LEFT
 *  axis on the same 100-base scale (the pool-"all" mean_close is an
 *  average of member rebased closes, so it only STARTS NEAR 100 — the
 *  explicit rebase makes every curve comparable at 100). */
const toSeriesRows = (
  resp: Awaited<ReturnType<typeof fetchMarketBetaChart>>,
): Array<{ date: string; close: number | null }> => {
  const rows = resp.aggregation
    .filter((r) => r.pool_size === "all")
    .map((r) => ({ date: r.date, close: r.mean_close }));
  const base = rows.find(
    (r) => r.close != null && Number.isFinite(r.close),
  )?.close ?? null;
  return rows.map((r) => ({
    date: r.date,
    close:
      base != null && r.close != null && Number.isFinite(r.close)
        ? (r.close * 100) / base
        : null,
  }));
};

/** Rebase a benchmark price response's close series to 100 at its first
 *  non-null close — the same base semantics as the industry composites
 *  (each member index rebased to 100 at its own history start), so the
 *  overlay shares the composites' ~100 scale on the left axis. */
const toBenchmarkSeries = (
  resp: Awaited<ReturnType<typeof fetchBenchmarkPriceChart>>,
): PairCurveSeries => {
  const base =
    resp.rows.find((r) => r.close != null && Number.isFinite(r.close))?.close ?? null;
  return {
    code: resp.code,
    label: resp.name || resp.code,
    rows: resp.rows.map((r) => ({
      date: r.date,
      close:
        base != null && r.close != null && Number.isFinite(r.close)
          ? (r.close * 100) / base
          : null,
    })),
  };
};

/** The debt mode's yield-curve series: the treasury curve's LEVEL at
 *  the benchmark tenor (GET /api/analysis/debt/yield-curve) carried on
 *  the PairCurveSeries shape — NOT rebased (it rides its own axis). */
const toYieldSeries = (
  code: string,
  label: string,
  resp: Awaited<ReturnType<typeof fetchDebtCurveSeries>>,
): PairCurveSeries => ({
  code,
  label,
  rows: resp.rows.map((r) => ({ date: r.date, close: r.yield_pct })),
});

export default function PairCurvesChart({
  industryA,
  industryB,
  scope = "industry",
  debtLeg,
  signalEvents = NO_PAIR_SIGNAL_EVENTS,
  selectedEventKey = null,
  ...base
}: Props) {
  const themeMode = useChartThemeMode();
  const [series, setSeries] = useState<[PairCurveSeries, PairCurveSeries] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // ---- Benchmark overlay state (dropdown list + picked code + series) ----
  const [benchmarks, setBenchmarks] = useState<IndustryAttributionBenchmarkEntry[]>([]);
  const [benchmarkCode, setBenchmarkCode] = useState("000300");
  const [benchSeries, setBenchSeries] = useState<PairCurveSeries | null>(null);
  const [benchLoading, setBenchLoading] = useState(false);

  const codeA = industryA?.code ?? "";
  const codeB = industryB?.code ?? "";
  const yieldLabel = industryB?.label ?? codeB;
  // the DEBT mode's yield leg (the benchmark leg when the page passes
  // none) — the curve + tenor the right-axis level fetches
  const leg = debtLeg ?? debtYieldLeg(codeB);
  const legCode = scope === "debt" ? leg.code : "";

  // The broad-market benchmark list, once — same source as the Benchmark
  // Attribution + Hypes & Drains dropdowns. Non-fatal: on failure the
  // dropdown is empty but the default 000300 still fetches below.
  useEffect(() => {
    let cancelled = false;
    fetchIndustryAttributionBenchmarks()
      .then((resp) => {
        if (!cancelled) setBenchmarks(resp.benchmarks);
      })
      .catch(() => {
        /* dropdown stays empty — the default benchmark still fetches */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // The picked benchmark's close series, refetched per code. Non-fatal —
  // a failure just drops the overlay, never blanks the pair curves. The
  // fetch rides the chart's `loading` prop so a refresh shows the corner
  // spinner instead of silently swapping the curve. The DEBT mode draws
  // the pair's two curves only — no overlay fetch, the stale series (if
  // any survives a mode switch) dropped.
  useEffect(() => {
    if (scope === "debt") {
      setBenchSeries(null);
      setBenchLoading(false);
      return;
    }
    if (!benchmarkCode) {
      setBenchSeries(null);
      setBenchLoading(false);
      return;
    }
    let cancelled = false;
    setBenchLoading(true);
    fetchBenchmarkPriceChart(benchmarkCode)
      .then((resp) => {
        if (cancelled) return;
        setBenchSeries(toBenchmarkSeries(resp));
        setBenchLoading(false);
      })
      .catch(() => {
        if (!cancelled) {
          setBenchSeries(null);
          setBenchLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [benchmarkCode, scope]);

  useEffect(() => {
    if (!codeA || !codeB) {
      setSeries(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    // the yield leg's display label (a string dep — the pair objects are
    // re-created on every browse click and must not refetch the curves)
    const yieldLabel = industryB?.label ?? codeB;
    // the mode decides the two legs' sources: the industry composites
    // (pool "all" mean_close, rebased by the component) or — the DEBT
    // mode — the index close (rebased) + the picked yield leg's level
    const fetchPair: Promise<[PairCurveSeries, PairCurveSeries]> = scope === "debt"
      ? Promise.all([
          fetchBenchmarkPriceChart(codeA),
          fetchDebtCurveSeries(leg.curve, leg.tenor),
        ]).then(([ra, ry]) => [
          toBenchmarkSeries(ra),
          toYieldSeries(codeB, yieldLabel, ry),
        ])
      : Promise.all([
          fetchMarketBetaChart(codeA),
          fetchMarketBetaChart(codeB),
        ]).then(([ra, rb]) => [
          { code: ra.industry_id, label: ra.industry_label, rows: toSeriesRows(ra) },
          { code: rb.industry_id, label: rb.industry_label, rows: toSeriesRows(rb) },
        ]);
    fetchPair
      .then(([a, b]) => {
        if (cancelled) return;
        setSeries([a, b]);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // yieldLabel IS industryB's label and legCode the picked leg's code as
    // string deps (the pair objects are re-created on every browse click
    // and must not refetch)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [codeA, codeB, scope, yieldLabel, legCode]);

  const option = useMemo(
    () =>
      series && industryA && industryB
        ? buildPairCurvesOption(
            { code: industryA.code, label: industryA.label, rows: series[0].rows },
            { code: industryB.code, label: industryB.label, rows: series[1].rows },
            themeMode,
            // the DEBT mode draws the pair's two curves only — no overlay
            scope === "debt" ? null : benchSeries,
            signalEvents,
            selectedEventKey,
            scope === "debt" ? debtCurvesOptions(leg) : undefined,
          )
        : null,
    // legCode (not the leg object) keys the memo: the page re-creates the
    // object per render
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [series, industryA, industryB, benchSeries, signalEvents, themeMode,
      selectedEventKey, scope, legCode],
  );

  // The Autocomplete's value entry (matched from the list by code; while the
  // list is still loading the raw code shows through a synthetic entry).
  const selectedBenchmark = useMemo(
    () =>
      benchmarks.find((b) => b.benchmark_code === benchmarkCode) ??
      (benchmarkCode
        ? { benchmark_code: benchmarkCode, benchmark_name: benchmarkCode, is_broad_market: true }
        : null),
    [benchmarks, benchmarkCode],
  );

  // ---- AI Ask (insight: signals.hedge-pair-curves) — the "?" rides the
  // benchmark dropdown row (the card's only in-chart header strip).
  // Authored text: static.docs `ui.hedge-pairs.curves`. ----
  const chartRef = useRef<ECharts | null>(null);
  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      insight: INSIGHT_PAGES.hedgePairCurves,
      intro: docs.text("ui.hedge-pairs.curves"),
      instruments: [industryA, industryB]
        .filter((x): x is PairIndustryRef => x !== null)
        .map((x) => ({ code: x.code, name: x.label, assetClass: "industry" })),
      state: {
        pair:
          industryA && industryB
            ? `${industryA.code} × ${industryB.code}`
            : "—",
        // the DEBT mode has no benchmark overlay (the pair's two curves only)
        benchmark: scope === "debt" ? "none" : (benchmarkCode || "none"),
      },
      notes: docs.notes("ui.hedge-pairs.curves"),
    }),
    [docs, industryA, industryB, benchmarkCode, scope],
  );
  const aiAskAddon = useAiAskAddon({
    title: "Hedge pair curves",
    option,
    spec: option != null ? aiAskSpec : null,
    getInstance: () => chartRef.current,
  });

  return (
    <BaseChart
      variant="bare"
      loading={loading || benchLoading}
      error={error ? `Failed to load ${scope === "debt" ? "index / yield" : "industry"} curves: ${error}` : null}
      option={option}
      emptyText={scope === "debt"
        ? "Pick a broad-market flagship index in the nav to draw its curve against the yield leg"
        : "Pick two industries in the nav to draw their composite curves"}
      height={400}
      onReady={(inst) => {
        chartRef.current = inst;
      }}
      {...base}
    >
      {/* Benchmark overlay dropdown — above the plot (BaseChart renders
          children in every state, so the pick survives loading refreshes).
          INDUSTRY scope only — the DEBT scope draws the pair's two curves
          only (index + the yield leg picked in the nav's Yield-leg row),
          so the overlay and its dropdown are hidden there. */}
      <Box
        sx={{
          display: "flex",
          alignItems: "center",
          gap: 1,
          mb: 0.5,
          px: 0.5,
        }}
      >
        {aiAskAddon}
        {scope !== "debt" && (
          <>
            <Typography variant="caption" sx={{ fontSize: "0.72rem", fontWeight: 600 }}>
              Benchmark
            </Typography>
            <Autocomplete
              size="small"
              sx={{ minWidth: 240, maxWidth: 360 }}
              options={benchmarks}
              loading={benchmarks.length === 0}
              loadingText="Loading benchmarks…"
              getOptionLabel={(b) =>
                `${b.benchmark_name} (${b.benchmark_code})${b.is_broad_market === true ? " ★" : ""}`
              }
              isOptionEqualToValue={(a, b) => a.benchmark_code === b.benchmark_code}
              value={selectedBenchmark}
              onChange={(_, newValue) => {
                setBenchmarkCode(newValue?.benchmark_code ?? "");
              }}
              renderInput={(params) => (
                <TextField
                  {...params}
                  size="small"
                  placeholder="Select benchmark"
                  sx={{ "& .MuiOutlinedInput-input": { fontSize: "0.75rem", py: 0.5 } }}
                />
              )}
            />
          </>
        )}
      </Box>
    </BaseChart>
  );
}
