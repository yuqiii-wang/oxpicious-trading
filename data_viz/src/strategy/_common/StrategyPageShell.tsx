/**
 * StrategyPageShell — shared layout for strategy pages.
 *
 * Provides the common page structure every strategy page needs:
 *   1. Header — back button + title + subtitle + sec_type toggle + CodeSearchBar
 *   2. SecClassificationNav — wired from useStrategyNav
 *   3. Loading / error states
 *   4. Content area (render prop) — strategy-specific chart + controls
 *
 * Usage:
 *   <StrategyPageShell nav={nav} title="MA-Spread Strategy" subtitle="...">
 *     {(searchCode) => (
 *       // strategy-specific content: run button, chart, decision table
 *     )}
 *   </StrategyPageShell>
 */
import type { ReactNode } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  IconButton,
  Typography,
} from "@mui/material";
import { ArrowBack } from "@mui/icons-material";
import { useNavigate } from "react-router-dom";
import CodeSearchBar from "@/components/CodeSearchBar";
import SecClassificationNav from "@/shared/components/sec-classification/SecClassificationNav";
import {
  SEC_TYPE_LABELS,
  SEC_TYPE_SHAPE,
  type NavScopeGroup,
} from "@/shared/components/sec-classification/navScope";
import type { MaSpreadSecType } from "@shared/types";
import type { StrategyNavState } from "./useStrategyNav";

interface StrategyPageShellProps {
  nav: StrategyNavState;
  title: string;
  subtitle: string;
  /** Where the back button navigates to. Default: "/strategy/forecast". */
  backPath?: string;
  /** Render prop — receives the selected searchCode (or null). */
  children: (searchCode: string | null) => ReactNode;
}

export default function StrategyPageShell({
  nav,
  title,
  subtitle,
  backPath = "/strategy/forecast",
  children,
}: StrategyPageShellProps) {
  const navigate = useNavigate();
  const itemKind =
    nav.secType === "etf" ? "ETF" : nav.secType === "index" ? "Index" : "Stock";
  const searchPlaceholder =
    nav.secType === "etf"
      ? "ETF code (e.g. 510050)"
      : nav.secType === "index"
        ? "Index code (e.g. 000300)"
        : "Stock code (e.g. 600000)";

  // The sec-type Scope group — inside the nav (2026-11-30; was a header
  // ToggleButtonGroup beside the search bar).
  const secTypeScopeGroup: NavScopeGroup<MaSpreadSecType> = {
    key: "secType",
    options: (["index", "etf", "stock"] as const).map((t) => ({
      value: t,
      label: SEC_TYPE_LABELS[t],
      tree: SEC_TYPE_SHAPE[t].tree,
      hideExchange: SEC_TYPE_SHAPE[t].hideExchange,
    })),
    value: nav.secType,
    onChange: (t) => nav.setSecType(t),
  };

  return (
    <Box>
      {/* Header */}
      <Box
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          gap: 2,
          flexWrap: "wrap",
        }}
      >
        <Box>
          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            <IconButton
              onClick={() => navigate(backPath)}
              size="small"
              aria-label="back to strategy forecast"
            >
              <ArrowBack />
            </IconButton>
            <Typography variant="h5" sx={{ fontWeight: 700 }}>
              {title}
            </Typography>
          </Box>
          <Typography variant="body2" color="text.secondary">
            {subtitle}
          </Typography>
        </Box>
        <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
          <CodeSearchBar
            activeCode={nav.searchCode}
            onSearch={nav.handleSearch}
            onClear={() => nav.setSearchCode(null)}
            placeholder={searchPlaceholder}
          />
        </Box>
      </Box>

      {/* Classification Nav — opens with its Scope row (the sec-type group). */}
      <SecClassificationNav
        scope={[secTypeScopeGroup]}
        sectors={nav.sectors}
        sectorId={nav.sectorId}
        industrySlug={nav.industrySlug}
        exchange={nav.exchange}
        onSectorChange={nav.handleSectorChange}
        onIndustryChange={nav.handleIndustryChange}
        onExchangeChange={nav.handleExchangeChange}
        strategies={nav.strategies}
        strategyId={nav.strategyId}
        themeSlug={nav.themeSlug}
        onStrategyChange={nav.handleStrategyChange}
        onThemeChange={nav.handleThemeChange}
        itemKind={itemKind}
        selectedItemCode={nav.searchCode}
        onItemSelected={nav.onItemSelected}
        onClearItemSelection={nav.onClearItemSelection}
        loading={nav.loading}
      />

      {nav.loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
          <CircularProgress size={32} />
        </Box>
      )}
      {nav.error && (
        <Alert severity="error" variant="filled" sx={{ mb: 2 }}>
          {nav.error}
        </Alert>
      )}

      {/* Strategy-specific content */}
      {!nav.loading && children(nav.searchCode)}
    </Box>
  );
}
