/**
 * BetaView — the Beta & Excess view (the Market Beta page's default).
 *
 * The canonical market-model view the page is named for: per selected
 * industry composite vs ONE broad-market benchmark —
 *   1. Stat cards   — full-window OLS β, annualized α, correlation, R²,
 *                     up/down capture, tracking error, annualized excess
 *                     (derived client-side from the aligned closes).
 *   2. Rebased/Excess chart — industry composite vs benchmark rebased to
 *                     100 at the visible window start, or the rebased
 *                     DIFFERENCE (the cumulative excess-return curve).
 *   3. Rolling beta — the server-computed windowed OLS β (60/120/252d) +
 *                     optional rolling ρ, with the β = 1 reference.
 *   4. Return scatter — daily returns (benchmark × industry) + the OLS fit
 *                     line for one picked industry.
 *
 * Data: ONE read-time fetch (GET /market-beta/beta) — the windowed OLS runs
 * in SQL over stats.industry_basic_stats + stats.index_basic_stats; no
 * pipeline table.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  Paper,
  Select,
  MenuItem,
  Stack,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from "@mui/material";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import type { ECharts } from "echarts";
import { fetchMarketBetaBeta } from "@/lib/api-client";
import type { MarketBetaBetaResponse } from "@shared/types";
import {
  buildBetaExcessOption,
  buildRollingBetaOption,
  buildBetaScatterOption,
  type BetaSeriesData,
  type BetaDisplayMode,
  type BetaWindow,
} from "./betaOption";
import { computeBetaFullStats, type BetaFullStats } from "./betaStats";

interface BetaIndustries {
  id: string;
  label: string;
}

const BETA_WINDOWS: BetaWindow[] = ["60", "120", "252"];

export function BetaView({
  benchmarkCode,
  selectedIndustries,
  refreshKey,
}: {
  benchmarkCode: string | null;
  selectedIndustries: BetaIndustries[];
  refreshKey: number;
}) {
  const themeMode = useChartThemeMode();
  const [resp, setResp] = useState<MarketBetaBetaResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Display toggles.
  const [displayMode, setDisplayMode] = useState<BetaDisplayMode>("rebased");
  const [betaWindow, setBetaWindow] = useState<BetaWindow>("120");
  const [showCorr, setShowCorr] = useState(false);
  // Which industry the scatter + stat emphasis follows (first by default).
  const [scatterId, setScatterId] = useState<string | null>(null);

  const industryIds = useMemo(
    () => selectedIndustries.map((s) => s.id),
    [selectedIndustries],
  );
  const idsKey = industryIds.join(",");

  // Fetch the beta series when the benchmark / selection / refresh changes.
  useEffect(() => {
    if (!benchmarkCode || industryIds.length === 0) {
      setResp(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchMarketBetaBeta(benchmarkCode, industryIds)
      .then((r) => {
        if (cancelled) return;
        setResp(r);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        setLoading(false);
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [benchmarkCode, idsKey, refreshKey]);

  // Series prepared for the option builders + per-industry labels.
  const labelById = useMemo(
    () => new Map(selectedIndustries.map((s) => [s.id, s.label] as const)),
    [selectedIndustries],
  );
  const series = useMemo<BetaSeriesData[]>(() => {
    if (!resp) return [];
    return resp.series
      .filter((s) => s.rows.length > 0)
      .map((s) => ({
        industry_id: s.industry_id,
        label: labelById.get(s.industry_id) ?? s.industry_id,
        rows: s.rows,
      }));
  }, [resp, labelById]);

  // Full-window stats per industry (client-side from the same rows).
  const statsByIndustry = useMemo(() => {
    const m = new Map<string, BetaFullStats>();
    if (!resp) return m;
    for (const s of resp.series) m.set(s.industry_id, computeBetaFullStats(s.rows));
    return m;
  }, [resp]);

  // The scatter's industry (default: the first with rows).
  const scatterIndustry = useMemo(() => {
    if (series.length === 0) return null;
    return series.find((s) => s.industry_id === scatterId) ?? series[0];
  }, [series, scatterId]);

  // ---- Visible-window tracking for the rebased/excess chart ---------------
  // The union date axis + the dataZoom window as [startIdx, endIdx] — the
  // rebase base per series is its first visible row (the page-wide idiom).
  const unionDates = useMemo(() => {
    const set = new Set<string>();
    for (const s of series) for (const r of s.rows) set.add(r.date);
    return Array.from(set).sort();
  }, [series]);
  const [visibleRange, setVisibleRange] = useState<{ start: number; end: number }>({ start: 0, end: 100 });
  const excessChartRef = useRef<ECharts | null>(null);
  useEffect(() => {
    const chart = excessChartRef.current;
    if (!chart) return;
    const handler = () => {
      try {
        const dz = (
          chart.getOption() as
            | { dataZoom?: Array<{ start?: number; end?: number }> }
            | undefined
        )?.dataZoom?.[0];
        setVisibleRange({
          start: typeof dz?.start === "number" ? dz.start : 0,
          end: typeof dz?.end === "number" ? dz.end : 100,
        });
      } catch {
        // Instance disposed mid-read (HMR / unmount) — skip this report.
      }
    };
    chart.on("datazoom", handler);
    return () => { chart.off("datazoom", handler); };
  }, [series.length, displayMode]);
  const visibleIdx = useMemo(() => {
    const n = unionDates.length;
    if (n === 0) return { start: 0, end: 0 };
    return {
      start: Math.floor((visibleRange.start / 100) * (n - 1)),
      end: Math.ceil((visibleRange.end / 100) * (n - 1)),
    };
  }, [unionDates, visibleRange]);

  // Scatter points (aligned daily returns) + the OLS fit for the fit line.
  const scatterData = useMemo(() => {
    if (!scatterIndustry) return null;
    const rows = scatterIndustry.rows;
    const points = [];
    for (let i = 1; i < rows.length; i++) {
      const prevI = rows[i - 1].industry_close;
      const prevB = rows[i - 1].benchmark_close;
      const curI = rows[i].industry_close;
      const curB = rows[i].benchmark_close;
      if (prevI == null || prevB == null || curI == null || curB == null) continue;
      if (prevI === 0 || prevB === 0) continue;
      points.push({
        date: rows[i].date,
        bench_return: (curB - prevB) / prevB,
        industry_return: (curI - prevI) / prevI,
      });
    }
    return points;
  }, [scatterIndustry]);
  const scatterStride = useMemo(() => {
    if (!scatterData) return 1;
    return Math.max(1, Math.ceil(scatterData.length / 1500));
  }, [scatterData]);

  if (!benchmarkCode) {
    return <Alert severity="info">Select a benchmark to see the beta view.</Alert>;
  }
  if (selectedIndustries.length === 0) {
    return <Alert severity="info">Select one or more industries to see their beta vs the benchmark.</Alert>;
  }

  const scatterStats = scatterIndustry
    ? statsByIndustry.get(scatterIndustry.industry_id) ?? null
    : null;

  return (
    <Stack spacing={1.5}>
      {error && <Alert severity="error">{`Failed to load beta series: ${error}`}</Alert>}
      {loading && !resp && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 3 }}>
          <CircularProgress size={28} />
        </Box>
      )}
      {!loading && !error && resp && series.length === 0 && (
        <Alert severity="warning">No beta data for the selected industries vs {benchmarkCode}.</Alert>
      )}

      {/* 1. Stat cards — one row per industry. */}
      {series.map((s) => {
        const st = statsByIndustry.get(s.industry_id);
        if (!st || st.count < 2) return null;
        return (
          <Paper key={s.industry_id} variant="outlined" sx={{ p: 1 }}>
            <Typography variant="subtitle2" sx={{ mb: 0.5 }}>{s.label}</Typography>
            <Box sx={{ display: "flex", gap: 1.5, flexWrap: "wrap" }}>
              <StatChip label={`β (${betaWindow}d rolling latest)`} value={latestBeta(s, betaWindow)} digits={2} />
              <StatChip label="β (full window)" value={st.beta} digits={2} />
              <StatChip label="α ann." value={st.alpha_annualized} digits={1} suffix="%" />
              <StatChip label="ρ" value={st.corr} digits={2} />
              <StatChip label="R²" value={st.r_squared} digits={2} />
              <StatChip label="Up capture" value={st.up_capture} digits={2} />
              <StatChip label="Down capture" value={st.down_capture} digits={2} />
              <StatChip label="Tracking error ann." value={st.tracking_error_annualized} digits={1} suffix="%" />
              <StatChip label="Excess ann." value={st.excess_annualized} digits={1} suffix="%" />
              <StatChip label="Pairs" value={st.count} digits={0} />
            </Box>
          </Paper>
        );
      })}

      {/* 2. Rebased / Excess chart. */}
      <BaseChart
        title={displayMode === "excess" ? "Cumulative Excess Return" : "Industry vs Benchmark (rebased)"}
        subtitle={
          displayMode === "excess"
            ? "Rebased-to-100 difference vs the benchmark, percentage points over the visible window"
            : "Rebased to 100 at the visible window start — drag the slider to re-rebase"
        }
        loading={loading}
        option={series.length > 0 ? buildBetaExcessOption(series, visibleIdx, displayMode, themeMode) : null}
        emptyText="No beta data for the selected industries"
        height={380}
        onReady={(c) => { excessChartRef.current = c; }}
      >
        <Box sx={{ display: "flex", justifyContent: "flex-end" }}>
          <ToggleButtonGroup
            value={displayMode}
            exclusive
            size="small"
            onChange={(_, v: BetaDisplayMode | null) => { if (v) setDisplayMode(v); }}
          >
            <ToggleButton value="rebased">Rebased</ToggleButton>
            <ToggleButton value="excess">Excess</ToggleButton>
          </ToggleButtonGroup>
        </Box>
      </BaseChart>

      {/* 3. Rolling beta (+ optional rolling correlation). */}
      <BaseChart
        title="Rolling Market Beta"
        subtitle="OLS β of the industry's daily returns on the benchmark's, per trailing window"
        loading={loading}
        option={series.length > 0 ? buildRollingBetaOption(series, betaWindow, showCorr, themeMode) : null}
        emptyText="No beta data for the selected industries"
        height={340}
      >
        <Box sx={{ display: "flex", justifyContent: "flex-end", gap: 1 }}>
          <Select
            size="small"
            value={betaWindow}
            onChange={(e) => setBetaWindow(e.target.value as BetaWindow)}
            sx={{ "& .MuiSelect-select": { py: 0.25, fontSize: "0.8rem" } }}
            inputProps={{ "aria-label": "Beta window" }}
          >
            {BETA_WINDOWS.map((w) => (
              <MenuItem key={w} value={w}>{`${w} days`}</MenuItem>
            ))}
          </Select>
          <ToggleButtonGroup
            value={showCorr ? ["corr"] : []}
            size="small"
            onChange={(_, v: string[]) => setShowCorr(v.includes("corr"))}
          >
            <ToggleButton value="corr">Rolling ρ</ToggleButton>
          </ToggleButtonGroup>
        </Box>
      </BaseChart>

      {/* 4. Return scatter + OLS fit for the picked industry. */}
      {series.length > 1 && scatterIndustry && (
        <Box sx={{ display: "flex", justifyContent: "flex-end" }}>
          <Select
            size="small"
            value={scatterIndustry.industry_id}
            onChange={(e) => setScatterId(String(e.target.value))}
            sx={{ minWidth: 220, "& .MuiSelect-select": { py: 0.25, fontSize: "0.8rem" } }}
            inputProps={{ "aria-label": "Scatter industry" }}
          >
            {series.map((s) => (
              <MenuItem key={s.industry_id} value={s.industry_id}>{s.label}</MenuItem>
            ))}
          </Select>
        </Box>
      )}
      {scatterIndustry && (
        <BaseChart
          title={`Return Scatter — ${scatterIndustry.label}`}
          subtitle={
            scatterStats?.beta != null
              ? `daily returns vs ${benchmarkCode} · OLS fit β=${scatterStats.beta.toFixed(2)} · α ann.=${scatterStats.alpha_annualized?.toFixed(1) ?? "-"}% · R²=${scatterStats.r_squared?.toFixed(2) ?? "-"}`
              : `daily returns vs ${benchmarkCode}`
          }
          loading={loading}
          option={scatterData && scatterData.length > 1
            ? buildBetaScatterOption(
                scatterData,
                {
                  beta: scatterStats?.beta ?? null,
                  alpha_daily: scatterStats?.alpha_daily ?? null,
                  r_squared: scatterStats?.r_squared ?? null,
                },
                scatterStride,
                themeMode,
              )
            : null}
          emptyText="Not enough aligned return pairs for the scatter"
          height={340}
        />
      )}
    </Stack>
  );
}

/** The latest non-null rolling beta for the selected window. */
function latestBeta(s: BetaSeriesData, windowKey: BetaWindow): number | null {
  const field =
    windowKey === "60" ? "beta_60" : windowKey === "120" ? "beta_120" : "beta_252";
  for (let i = s.rows.length - 1; i >= 0; i--) {
    const v = s.rows[i][field];
    if (v != null) return v;
  }
  return null;
}

function StatChip({
  label, value, digits, suffix,
}: {
  label: string;
  value: number | null | undefined;
  digits: number;
  suffix?: string;
}) {
  const display =
    value == null || !Number.isFinite(value)
      ? "-"
      : `${value.toFixed(digits)}${suffix ?? ""}`;
  return (
    <Tooltip title={label}>
      <Box sx={{ minWidth: 92 }}>
        <Typography variant="caption" color="text.secondary" sx={{ display: "block" }}>
          {label}
        </Typography>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>{display}</Typography>
      </Box>
    </Tooltip>
  );
}
