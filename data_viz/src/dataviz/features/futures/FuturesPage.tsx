/**
 * Futures page — futures curve visualization (CFFEX + the offshore
 * China-A50 families: CN = SGX FTSE A50, MCA = HKEX MSCI A50 Connect).
 *
 * Uses the shared classification nav kit (SecNavShell + useSecNav, `futures`
 * scope): venue (All / CFFEX / HKEX / SGX) × contract type (股指期货 /
 * 国债期货) → product chips + CodeSearchBar + Refresh.
 *
 *  • Multi-line ECharts (one line per contract)
 *      - Blue gradient for active qualifying contracts (nearer = darker)
 *      - Ghost very-light-grey for matured contracts
 *  • Future/History toggle (additive — history shows matured in clearer grey)
 */
import { useEffect, useMemo, useState } from "react";
import {
  Box,
  Stack,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import {
  SecNavShell,
  useSecNav,
  createFuturesThemesSource,
  venueForFuturesProduct,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import {
  fetchFuturesCombined,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type {
  FuturesCombinedResponse,
  FuturesRow,
} from "@shared/types";
import { buildFuturesChartOption, type ZoomRange } from "./chartOption";

type ViewMode = "future" | "history";

const FUTURES_THEMES_SOURCES: { futures: SecNavThemesSource } = {
  futures: createFuturesThemesSource(),
};

export default function FuturesPage() {
  const themeMode = useChartThemeMode();

  const nav = useSecNav({
    themesSources: FUTURES_THEMES_SOURCES,
    defaultSecType: "futures",
    dataLabel: "futures",
    partialSearch: true,
    onInvalidateCache: () => invalidateCacheForPrefix("/api/futures/"),
  });

  const product = nav.searchCode ?? "";
  const refreshKey = nav.refreshKey;

  const [data, setData] = useState<FuturesCombinedResponse | null>(null);
  // Starts true: the initial product resolves once the nav products load and
  // immediately fires the combined fetch, avoiding a misleading empty flash.
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<ViewMode>("future");
  const [zoomRange, setZoomRange] = useState<ZoomRange | undefined>(undefined);

  // Reset zoom window when switching futures product
  useEffect(() => {
    setZoomRange(undefined);
  }, [product]);

  // Load combined data for the selected product
  useEffect(() => {
    if (!product) {
      setData(null);
      setLoading(nav.loading);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchFuturesCombined(product)
      .then((d) => {
        if (cancelled) return;
        setData(d);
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
  }, [product, refreshKey, nav.loading]);

  const handleViewModeChange = (
    _e: React.MouseEvent<HTMLElement>,
    value: ViewMode | null,
  ) => {
    if (value !== null) setViewMode(value);
  };

  const chartOption = useMemo(() => {
    if (!data) return null;
    return buildFuturesChartOption(themeMode, data, viewMode, zoomRange);
  }, [themeMode, data, viewMode, zoomRange]);

  const handleDataZoom = (params: unknown) => {
    const p = params as { batch?: Array<{ start?: number; end?: number }> };
    if (p?.batch && p.batch.length > 0) {
      const batch = p.batch[0];
      if (batch.start != null && batch.end != null) {
        setZoomRange((prev) => {
          if (prev && prev.start === batch.start && prev.end === batch.end) {
            return prev;
          }
          return { start: batch.start!, end: batch.end! };
        });
      }
    }
  };

  const onEvents = useMemo(
    () => ({
      dataZoom: handleDataZoom,
    }),
    [],
  );

  const summary = useMemo(() => {
    if (!data) return null;
    const active = data.contracts.filter((c) => c.is_alive).length;
    const matured = data.contracts.filter((c) => !c.is_alive).length;
    return {
      active,
      matured,
      nDays: data.dates.length,
      d0: data.dates[0],
      d1: data.dates[data.dates.length - 1],
      contractType: data.contract_type,
    };
  }, [data]);

  const productLabel = product
    ? (nav.findItemName(product) ?? data?.product_name ?? product)
    : "—";
  const venue = product ? venueForFuturesProduct(product) : "";
  const underlyingLabel =
    data?.underlying_name && data?.underlying_code
      ? ` · underlying ${data.underlying_code} (${data.underlying_name})`
      : "";
  const subtitle = (
    <>
      {product ? `${product} ${productLabel}` : "—"}
      {venue ? ` · ${venue}` : ""}
      {data ? ` · ${data.contract_type === "bond" ? "bond" : "index"} future` : ""}
      {underlyingLabel}
    </>
  );

  return (
    <SecNavShell
      nav={nav}
      title="Futures"
      subtitle={subtitle}
      secTypes={["futures"]}
      refreshTooltip="Refresh futures data (bypass cache)"
      errorPrefix="futures products"
      hideContentWhileLoading={false}
    >
      <Stack spacing={2}>
        <Box
          sx={{
            display: "flex",
            gap: 2,
            flexWrap: "wrap",
            alignItems: "center",
          }}
        >
          <ToggleButtonGroup
            value={viewMode}
            exclusive
            onChange={handleViewModeChange}
            size="small"
          >
            <ToggleButton value="future">Future</ToggleButton>
            <ToggleButton value="history">History</ToggleButton>
          </ToggleButtonGroup>

          {summary && chartOption && (
            <Typography variant="caption" color="text.secondary">
              {summary.active} active · {summary.matured} matured ·{" "}
              {summary.nDays} trading days · {summary.d0} → {summary.d1} ·{" "}
              {summary.contractType}
            </Typography>
          )}
        </Box>

        <BaseChart
          variant="bare"
          option={chartOption}
          height={520}
          minHeight={360}
          loading={loading}
          error={error ? `Failed to load futures data: ${error}` : null}
          emptyText="No futures data"
          onEvents={onEvents}
        />
      </Stack>
    </SecNavShell>
  );
}

// Re-export Row type for the chartOption builder if needed later
export type { FuturesRow };
