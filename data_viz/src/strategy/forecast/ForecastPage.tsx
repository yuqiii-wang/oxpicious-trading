/**
 * ForecastPage — the Strategy → Forecast tab (/strategy/forecast).
 *
 * Next-day ±kσ scenario register across index / etf / stock (important stocks
 * rank 0-1 only) / debt (ChinaBond yield curves × standard tenors):
 *   - Equity scopes (index/etf/stock): ±1σ/±2σ/±3σ next-day closes from 20d
 *     return σ evaluating close-derivable analysis_signals rule cells. Stock
 *     is gated to curated important stocks (importance_rank <= 1).
 *   - Debt scope: additive ±1σ/±2σ/±3σ next-day yields from 20d Δy σ
 *     evaluating the three Roof/Floor Trendlines curve rules (debt_rf_reject,
 *     debt_rf_touch, debt_rf_trendline_reject) against anchor session bands.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from "@mui/material";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import type { StrategySecType } from "@shared/types";
import {
  fetchForecast,
  fetchThemes as fetchEtfThemes,
  fetchEtfStrategyThemes,
  fetchIndexStrategyThemes,
  fetchIndexThemes,
  fetchStockStrategyThemes,
  fetchStockThemes,
  fetchStrategyDebtTenors,
  fetchStrategyImportantStocks,
  fetchStrategyProcessResult,
  forecastRunTag,
  invalidateCacheForPrefix,
  runForecast,
  type ForecastNextDayRow,
} from "@/lib/api-client";
import {
  DEBT_NAV_SOURCE,
  SecNavShell,
  useSecNav,
  type SecNavSecType,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import { ChipRow } from "@/shared/components/sec-classification/ChipRow";
import { useChartData } from "@/shared/charts/base-chart";
import { fmtDateTime } from "@/shared/datetime";
import { ForecastSignalsTable } from "./ForecastSignalsTable";
import { useForecastRunPoll } from "./useForecastRunPoll";

const FORECAST_SEC_TYPES: SecNavSecType[] = ["index", "etf", "stock", "debt"];
const SIGMA_RUNGS = [1, 2, 3] as const;

const THEMES_SOURCES: Partial<Record<SecNavSecType, SecNavThemesSource>> = {
  etf: {
    themes: (exchange) => fetchEtfThemes(exchange),
    strategyThemes: (exchange) => fetchEtfStrategyThemes(exchange),
  },
  index: {
    themes: (exchange) => fetchIndexThemes(exchange),
    strategyThemes: (exchange) => fetchIndexStrategyThemes(exchange),
  },
  stock: {
    themes: (exchange) => fetchStockThemes(exchange),
    strategyThemes: (exchange) => fetchStockStrategyThemes(exchange),
  },
  debt: DEBT_NAV_SOURCE,
};

const CACHE_PREFIXES: Partial<Record<SecNavSecType, string[]>> = {
  etf: ["/api/etf-margin/themes", "/api/etf-margin/strategy-themes"],
  index: ["/api/index/themes", "/api/index/strategy-themes"],
  stock: [
    "/api/stock/themes",
    "/api/stock/strategy-themes",
    "/api/strategy/important-stocks",
  ],
  debt: ["/api/analysis/debt/themes", "/api/strategy/debt-tenors"],
};

function normCode(code: string): string {
  return code.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");
}

/** Extract curve prefix and tenor suffix from `<curve>_<tenor>`. */
function splitDebtKey(code: string): { curve: string; tenor: string } {
  const sep = code.lastIndexOf("_");
  if (sep <= 0) return { curve: code, tenor: "" };
  return { curve: code.slice(0, sep), tenor: code.slice(sep + 1) };
}

export default function ForecastPage() {
  const [activeSecType, setActiveSecType] = useState<StrategySecType>("index");
  const [rows, setRows] = useState<ForecastNextDayRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [triggeredOnly, setTriggeredOnly] = useState(true);
  const [sigmaFilter, setSigmaFilter] = useState<number[]>([SIGMA_RUNGS[0]]);
  const [pickedTenor, setPickedTenor] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [failureTail, setFailureTail] = useState<string | null>(null);

  const tag = forecastRunTag(activeSecType);
  const isDebt = activeSecType === "debt";

  const importantStocksData = useChartData(
    () =>
      activeSecType === "stock"
        ? fetchStrategyImportantStocks()
        : Promise.resolve(null),
    [activeSecType],
  );
  const importantStockSet = useMemo(() => {
    const list = importantStocksData.data;
    if (!list || list.length === 0) return null;
    return new Set(list.map(normCode));
  }, [importantStocksData.data]);

  const debtTenorsData = useChartData(
    () => (isDebt ? fetchStrategyDebtTenors() : Promise.resolve(null)),
    [isDebt],
  );

  // Registered codes from loaded rows (for debt, map `<curve>_<tenor>` -> `<curve>`).
  const registeredCodes = useMemo(() => {
    const set = new Set<string>();
    for (const r of rows) {
      set.add(isDebt ? splitDebtKey(r.code).curve.toUpperCase() : normCode(r.code));
    }
    return set;
  }, [rows, isDebt]);

  const isCodeAllowed = useMemo(() => {
    if (activeSecType === "stock") {
      if (!importantStockSet) return undefined;
      return (code: string) => {
        const nc = normCode(code);
        if (!importantStockSet.has(nc)) return false;
        return rows.length === 0 || registeredCodes.has(nc);
      };
    }
    if (rows.length === 0) return undefined;
    return (code: string) => registeredCodes.has(normCode(code));
  }, [activeSecType, importantStockSet, rows.length, registeredCodes]);

  const codeRefusedMessage =
    activeSecType === "stock"
      ? "Only important stocks (rank 0–1: mega-heavyweights, CSI 300 & STAR 50) are enabled for forecast"
      : isDebt
        ? "No forecast registered for this yield curve"
        : `No forecast registered for this ${activeSecType}`;

  const nav = useSecNav({
    themesSources: THEMES_SOURCES,
    defaultSecType: "index",
    dataLabel: "forecast",
    isCodeAllowed,
    codeRefusedMessage,
    onInvalidateCache: () => {
      const prefixes = CACHE_PREFIXES[nav.secType] ?? [];
      for (const prefix of prefixes) invalidateCacheForPrefix(prefix);
      invalidateCacheForPrefix("/api/strategy/forecast");
    },
  });

  const navSecType = nav.secType as StrategySecType;
  useEffect(() => {
    if (navSecType !== activeSecType) {
      setActiveSecType(navSecType);
      setPickedTenor(null);
      setSubmitError(null);
      setFailureTail(null);
    }
  }, [navSecType, activeSecType]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchForecast(activeSecType, null);
      setRows(res.rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [activeSecType]);

  useEffect(() => {
    void load();
  }, [load, nav.refreshKey]);

  // Available debt tenors for the nav Tenor filter row (narrowed to picked curve when set).
  const availableDebtTenors = useMemo(() => {
    if (!isDebt) return [];
    const map: Record<string, string[]> = debtTenorsData.data ?? {};
    if (nav.searchCode) return map[nav.searchCode] ?? [];
    const seen = new Set<string>();
    const ordered = ["1y", "3y", "5y", "10y", "30y", "short", "long", "all"];
    for (const list of Object.values(map)) {
      for (const t of list) seen.add(t);
    }
    return [
      ...ordered.filter((t) => seen.has(t)),
      ...[...seen].filter((t) => !ordered.includes(t)),
    ];
  }, [isDebt, debtTenorsData.data, nav.searchCode]);

  const tenorRow =
    isDebt && availableDebtTenors.length > 0 ? (
      <ChipRow label="Tenor" chipSize="small">
        <Chip
          size="small"
          label="All"
          color={pickedTenor == null ? "primary" : "default"}
          variant={pickedTenor == null ? "filled" : "outlined"}
          onClick={() => setPickedTenor(null)}
        />
        {availableDebtTenors.map((t) => (
          <Chip
            key={t}
            size="small"
            label={t}
            color={t === pickedTenor ? "primary" : "default"}
            variant={t === pickedTenor ? "filled" : "outlined"}
            onClick={() => setPickedTenor(t === pickedTenor ? null : t)}
          />
        ))}
      </ChipRow>
    ) : null;

  const navCodeSet = useMemo<Set<string> | null>(() => {
    if (nav.searchCode) {
      return new Set([normCode(nav.searchCode)]);
    }
    if (nav.sectorId) {
      const set = new Set<string>();
      const sec = nav.sectors.find((s) => s.sector_id === nav.sectorId);
      if (sec) {
        for (const ind of sec.industries) {
          if (
            !nav.industrySlug ||
            ind.industry_slug === nav.industrySlug ||
            ind.industry_id === nav.industrySlug
          ) {
            for (const it of ind.items) set.add(normCode(it.code));
          }
        }
      }
      return set;
    }
    if (nav.strategyId) {
      const set = new Set<string>();
      const strat = nav.strategies.find((s) => s.sector_id === nav.strategyId);
      if (strat) {
        for (const th of strat.industries) {
          if (
            !nav.themeSlug ||
            th.industry_slug === nav.themeSlug ||
            th.industry_id === nav.themeSlug
          ) {
            for (const it of th.items) set.add(normCode(it.code));
          }
        }
      }
      return set;
    }
    if (nav.sectors.length === 0 && nav.strategies.length === 0) return null;
    const set = new Set<string>();
    for (const sec of nav.sectors) {
      for (const ind of sec.industries) {
        for (const it of ind.items) set.add(normCode(it.code));
      }
    }
    for (const strat of nav.strategies) {
      for (const th of strat.industries) {
        for (const it of th.items) set.add(normCode(it.code));
      }
    }
    return set;
  }, [
    nav.searchCode,
    nav.sectorId,
    nav.industrySlug,
    nav.strategyId,
    nav.themeSlug,
    nav.sectors,
    nav.strategies,
  ]);

  const scopeRows = useMemo(
    () =>
      rows.filter((r) => {
        if (!sigmaFilter.includes(Number(r.sigma_mult))) return false;
        if (isDebt) {
          const { curve, tenor } = splitDebtKey(r.code);
          if (pickedTenor && tenor !== pickedTenor) return false;
          if (navCodeSet && !navCodeSet.has(curve.toUpperCase())) return false;
          return true;
        }
        if (navCodeSet && !navCodeSet.has(normCode(r.code))) return false;
        return true;
      }),
    [rows, sigmaFilter, navCodeSet, isDebt, pickedTenor],
  );

  const filtered = useMemo(
    () => (triggeredOnly ? scopeRows.filter((r) => r.trigger_no > 0) : scopeRows),
    [scopeRows, triggeredOnly],
  );

  const runAt = useMemo(() => {
    if (rows.length === 0) return null;
    return rows.reduce<string | null>(
      (max, r) => (max == null || r.updated_at > max ? r.updated_at : max),
      null,
    );
  }, [rows]);

  const onSettled = useCallback(
    async (exitCode: number | null) => {
      if (exitCode === 0 || exitCode === null) {
        invalidateCacheForPrefix("/api/strategy/forecast");
        await load();
        return;
      }
      try {
        const result = await fetchStrategyProcessResult(tag);
        const lines = (result.stderr || result.stdout || "").trim();
        setFailureTail(
          lines ? lines.split("\n").slice(-5).join("\n") : `exit ${exitCode}`,
        );
      } catch {
        setFailureTail(`exit ${exitCode}`);
      }
    },
    [load, tag],
  );

  const poll = useForecastRunPoll({ tag, onSettled });

  const handleRun = useCallback(async () => {
    setSubmitError(null);
    setFailureTail(null);
    try {
      const res = await runForecast(activeSecType, tag);
      if (!res.accepted && !res.already_running) {
        setSubmitError(res.error ?? "the strategist refused the run");
      }
      poll.refresh();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : String(err));
    }
  }, [activeSecType, poll, tag]);

  const allLabel =
    activeSecType === "debt"
      ? pickedTenor
        ? `All debt curves (${pickedTenor})`
        : "All debt curves"
      : activeSecType === "stock"
        ? "Important stocks (rank 0–1)"
        : activeSecType === "etf"
          ? "All ETFs"
          : "All indices";

  const scopeLabel = nav.searchCode
    ? `${nav.searchCode}${nav.findItemName(nav.searchCode) ? ` ${nav.findItemName(nav.searchCode)}` : ""}${isDebt && pickedTenor ? ` · ${pickedTenor}` : ""}`
    : nav.sectorId || nav.strategyId
      ? `${nav.headerLabel}${isDebt && pickedTenor ? ` · ${pickedTenor}` : ""}`
      : allLabel;

  const modelPhrase = isDebt
    ? "±1σ/±2σ/±3σ next-day yields from 20d Δy σ · Roof/Floor Trendlines triggers (yield high = BUY, yield low = SELL)"
    : "±1σ/±2σ/±3σ next-day closes from 20d return σ · which strategy signal would trigger under each close";

  return (
    <SecNavShell
      nav={nav}
      secTypes={FORECAST_SEC_TYPES}
      title="Forecast — next-day σ scenarios"
      backPath="/strategy/singleton"
      backLabel="back to strategy singleton"
      subtitle={
        <>
          {scopeLabel} · {modelPhrase}
          {" · "}
          <Tooltip
            title="When the forecast register last wrote these rows (strategy.forecast_next_day.updated_at — the nightly run, a Run Strategy of the nightly portfolio (its run hook re-forecasts the codes it wrote), or the last Run Forecast)"
            arrow
          >
            <span>run at {fmtDateTime(runAt)}</span>
          </Tooltip>
        </>
      }
      refreshTooltip="Refresh forecast register and classification trees (bypass cache)"
      errorPrefix="classification data"
      navRows={tenorRow}
      hideContentWhileLoading={false}
      allowAll
      headerExtra={
        <>
          {loading || poll.refreshing ? (
            <Tooltip title="loading">
              <CircularProgress size={20} />
            </Tooltip>
          ) : null}
          <Tooltip title="Triggered shows only scenarios with fired signals (default); All also includes no-signal scenarios">
            <ToggleButtonGroup
              size="small"
              exclusive
              value={triggeredOnly ? "triggered" : "all"}
              onChange={(_, v: "triggered" | "all" | null) => {
                if (v !== null) setTriggeredOnly(v === "triggered");
              }}
              aria-label="signal trigger filter"
            >
              <ToggleButton value="triggered" sx={{ px: 1.25, py: 0.25 }}>
                Triggered
              </ToggleButton>
              <ToggleButton value="all" sx={{ px: 1.25, py: 0.25 }}>
                All
              </ToggleButton>
            </ToggleButtonGroup>
          </Tooltip>
          <Tooltip title="Which σ rungs of the ladder to show (1σ / 2σ / 3σ next-day scenarios)">
            <ToggleButtonGroup
              size="small"
              value={sigmaFilter}
              onChange={(_, v: number[]) => {
                if (v.length) setSigmaFilter(v);
              }}
              aria-label="sigma filter"
            >
              {SIGMA_RUNGS.map((k) => (
                <ToggleButton key={k} value={k} sx={{ px: 1.5, py: 0.25 }}>
                  {k}σ
                </ToggleButton>
              ))}
            </ToggleButtonGroup>
          </Tooltip>
          <Tooltip
            title={
              activeSecType === "stock"
                ? "Runs strategy.forecast_next_day for curated important stocks (importance_rank <= 1)"
                : `Runs strategy.forecast_next_day for ${activeSecType}`
            }
          >
            <span>
              <Button
                variant="contained"
                color="primary"
                onClick={handleRun}
                disabled={poll.active}
                startIcon={
                  poll.active ? (
                    <CircularProgress size={16} color="inherit" />
                  ) : (
                    <PlayArrowIcon />
                  )
                }
              >
                {poll.active ? "Running…" : "Run Forecast"}
              </Button>
            </span>
          </Tooltip>
        </>
      }
    >
      {poll.active ? (
        <Alert severity="info" sx={{ mb: 1.5 }}>
          The forecast pipeline ({activeSecType}) is running on the strategist —
          the table reloads when it finishes.
        </Alert>
      ) : null}
      {error ? (
        <Alert severity="error" sx={{ mb: 1.5 }}>
          {error}
        </Alert>
      ) : null}
      {submitError ? (
        <Alert severity="error" sx={{ mb: 1.5 }}>
          {submitError}
        </Alert>
      ) : null}
      {failureTail ? (
        <Alert severity="error" sx={{ mb: 1.5 }}>
          Forecast run failed — stderr tail:
          <Box component="pre" sx={{ m: 0.5, whiteSpace: "pre-wrap" }}>
            {failureTail}
          </Box>
        </Alert>
      ) : null}

      <Box>
        {rows.length > 0 && filtered.length === 0 ? (
          <Typography
            variant="body2"
            color="text.secondary"
            sx={{ py: 6, textAlign: "center" }}
          >
            {triggeredOnly && scopeRows.length > 0
              ? "No triggered signals for the selected scope and σ rungs — switch to All or enable 2σ/3σ."
              : "No forecast scenarios match the selected classification and σ rungs."}
          </Typography>
        ) : (
          <ForecastSignalsTable
            rows={filtered}
            loading={loading}
            secType={activeSecType}
          />
        )}
      </Box>
    </SecNavShell>
  );
}
