/**
 * Futures Analysis page — futures basis + correlation analysis (CFFEX index &
 * bond + offshore HKEX/SGX China A50).
 *
 * Layout:
 *   • SecNavShell (`futures` scope) — venue (All / CFFEX / HKEX / SGX) ×
 *     contract type (股指期货 / 国债期货) → product chips + CodeSearchBar +
 *     Refresh + back button
 *   • Future | History view toggle
 *   • FuturesCharts — 3 plots:
 *       1. Futures price curves (identical to Data Viz) with gap_price_vs_underlying
 *          added to the tooltip for each contract.
 *       2. Correlation (corr_price_vs_underlying, 20d rolling) per contract.
 *       3. Basis convergence (contrarian): signed futures−spot gap (bps) per
 *          contract decaying into the zero line toward expiry, with expiry-gap
 *          and yesterday-gap markers.
 */
import { useEffect, useState } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  Stack,
  ToggleButton,
  ToggleButtonGroup,
} from "@mui/material";
import {
  SecNavShell,
  useSecNav,
  createFuturesThemesSource,
  venueForFuturesProduct,
  type SecNavThemesSource,
} from "@/shared/components/sec-nav";
import {
  fetchFuturesCombined,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { FuturesCombinedResponse } from "@shared/types";
import { FuturesCharts } from "./FuturesCharts";

type ViewMode = "future" | "history";

const FUTURES_THEMES_SOURCES: { futures: SecNavThemesSource } = {
  futures: createFuturesThemesSource(),
};

export default function FuturesAnalysisPage() {
  const nav = useSecNav({
    themesSources: FUTURES_THEMES_SOURCES,
    defaultSecType: "futures",
    dataLabel: "futures",
    partialSearch: true,
    onInvalidateCache: () => {
      invalidateCacheForPrefix("/api/futures/");
      invalidateCacheForPrefix("/api/analysis/futures/");
    },
  });

  const product = nav.searchCode ?? "";
  const refreshKey = nav.refreshKey;

  const [data, setData] = useState<FuturesCombinedResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<ViewMode>("future");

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
      title="Futures Analysis"
      subtitle={subtitle}
      backPath="/analysis/derivatives"
      backLabel="back to derivatives"
      secTypes={["futures"]}
      refreshTooltip="Refresh futures data (bypass cache)"
      errorPrefix="futures products"
      hideContentWhileLoading={false}
    >
      <Stack spacing={2}>
        {/* View toggle */}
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
        </Box>

        {/* Loading / Error */}
        {loading && (
          <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
            <CircularProgress size={32} />
          </Box>
        )}
        {error && (
          <Alert severity="error" variant="filled">
            Failed to load futures data: {error}
          </Alert>
        )}

        {/* Charts */}
        {!loading && !error && data && product && (
          <FuturesCharts
            product={product}
            combinedData={data}
            viewMode={viewMode}
            refreshKey={refreshKey}
          />
        )}
      </Stack>
    </SecNavShell>
  );
}
