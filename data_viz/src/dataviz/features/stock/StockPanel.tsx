/**
 * StockPanel — single stock chart + dataZoom.
 *
 * Layout (mirrors IndexPanel + StockOhlcExpansionChart but without intraday
 * expansion — 5-min intraday bars are not yet collected for stocks):
 *   • Daily OHLC + MA5/MA20/MA60/MA120 (computed client-side from close) +
 *     PE ratio on a twin axis (when available — only SZSE stocks publish PE
 *     via the source endpoint).
 *   • In-chart dataZoom (windowing) per panel.
 *
 * The OHLC chart itself is the shared `OhlcChart` component, reused by
 * the composition pie expansion (StockOhlcExpansionChart) so the two render
 * identically. This file owns only the ChartCard chrome, the dataZoom window,
 * and the return badges; `hasOhlc`/`hasPe` are computed here only to drive the
 * subtitle (the chart recomputes them internally).
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Alert, Box, Button, Chip, Stack } from "@mui/material";
import { Business as BusinessIcon, People as PeopleIcon } from "@mui/icons-material";
import type { ECharts } from "echarts";
import ChartCard from "@/shared/components/ChartCard";
import OhlcModeToggle from "@/shared/components/OhlcModeToggle";
import RefreshButton from "@/components/RefreshButton";
import SecHoldersTable from "@/components/SecHoldersTable";
import SecIssuerPanel from "@/components/SecIssuerPanel";
import { invalidateSecHoldersCache, invalidateSecIssuerCache } from "@/lib/api-client";
import { OhlcChart } from "@/ui/OhlcChart";
import { useAiAskAddon, INSIGHT_PAGES } from "@/shared/ai-ask";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs, compactDefined } from "@/shared/docs";
import { fmtPct } from "@/lib/series";
import { type OhlcMode } from "@/lib/ohlc";
import { useExclusiveOpen } from "@/hooks/useExclusiveOpen";
import { UP_COLOR, DOWN_COLOR } from "@/theme/chart-palette";
import type { StockBundle } from "@shared/types";

interface Props {
  stock: StockBundle;
  /** Optional default window (inclusive date strings). When provided
   *  the dataZoom initializes to the range covering [defaultStartDate,
   *  defaultEndDate] inside this stock's rows — used to align multiple panels
   *  to the shortest common time range. */
  defaultStartDate?: string;
  defaultEndDate?: string;
  /** Optional callback fired when the user clicks any date on the chart. */
  onDateClick?: (date: string) => void;
  /** Insight-registry item for the Ask AI metrics table — the Dividends
   *  page overrides the PE default. */
  insightPage?: { tab: string; page: string };
}

/** The panel's expansion panels under the chart — the button row's
 *  EXCLUSIVE accordion (useExclusiveOpen: one open at a time). */
type ExpansionPanel = "issuer" | "holders";

/** ChartCard height with every expansion panel folded. */
const BASE_CARD_HEIGHT = 360;
/** How much each expansion panel grows the card (the open one only). */
const EXPANSION_PANEL_GROW: Record<ExpansionPanel, number> = {
  issuer: 120,
  holders: 440,
};

function retBadge(values: Array<number | null>, idxFromEnd: number): number | null {
  const finiteVals = values.filter((v): v is number => v != null && Number.isFinite(v));
  if (finiteVals.length <= idxFromEnd) return null;
  const vnow = finiteVals[finiteVals.length - 1];
  const vthen = finiteVals[finiteVals.length - 1 - idxFromEnd];
  if (!Number.isFinite(vnow) || !Number.isFinite(vthen) || Math.abs(vthen) < 1e-9) return null;
  return (vnow / vthen - 1) * 100;
}

function ReturnBadges({ stock }: { stock: StockBundle }) {
  const close = stock.rows.map((r) => r.close);
  const r1m = retBadge(close, Math.min(21, close.length - 1));
  const r3m = retBadge(close, Math.min(63, close.length - 1));
  const r6m = retBadge(close, Math.min(126, close.length - 1));
  const rtot = retBadge(close, close.length - 1);

  const fmt = (v: number | null, label: string) => {
    if (v == null) return null;
    const color = v >= 0 ? UP_COLOR : DOWN_COLOR;
    return (
      <Chip
        key={label}
        label={`${label} ${v >= 0 ? "+" : ""}${fmtPct(v)}`}
        size="small"
        variant="outlined"
        sx={{
          fontSize: "0.65rem",
          height: 18,
          borderColor: color,
          color,
          fontWeight: 600,
        }}
      />
    );
  };

  return (
    <Stack direction="row" spacing={0.5} alignItems="center" flexWrap="wrap" useFlexGap>
      {fmt(r1m, "1M")}
      {fmt(r3m, "3M")}
      {fmt(r6m, "6M")}
      {fmt(rtot, "Tot")}
    </Stack>
  );
}

export default function StockPanel({ stock, defaultStartDate, defaultEndDate, onDateClick, insightPage = INSIGHT_PAGES.peBaseline }: Props) {
  const allRows = stock.rows;
  // OHLC display mode — "percentage" (default) rebases OHLC + MAs to % change
  // from the first valid close; "absolute" shows raw prices.
  const [ohlcMode, setOhlcMode] = useState<OhlcMode>("percentage");
  // The button row's expansion panels are EXCLUSIVE (useExclusiveOpen):
  // at most one of Issuer / Holders is open — clicking a button opens that
  // panel and folds the other. Issuer = who issues the stock (管理人 /
  // 上市公司), Holders = who holds it (前十大股东); the open panel's content
  // sets the ChartCard height (EXPANSION_PANEL_GROW).
  const [openPanel, togglePanel, closePanels] = useExclusiveOpen<ExpansionPanel>();
  const issuerOpen = openPanel === "issuer";
  const holdersOpen = openPanel === "holders";
  const [holdersRefreshKey, setHoldersRefreshKey] = useState(0);
  const [holdersLoading, setHoldersLoading] = useState(false);
  const [issuerRefreshKey, setIssuerRefreshKey] = useState(0);
  const [issuerLoading, setIssuerLoading] = useState(false);

  const handleHoldersRefresh = () => {
    invalidateSecHoldersCache(stock.code);
    setHoldersRefreshKey((k) => k + 1);
  };
  const handleIssuerRefresh = () => {
    invalidateSecIssuerCache(stock.code);
    setIssuerRefreshKey((k) => k + 1);
  };

  // Collapse the open expansion panel whenever the displayed stock or date
  // window changes.
  useEffect(() => {
    closePanels();
  }, [stock.code, allRows.length, defaultStartDate, defaultEndDate, closePanels]);

  // Initial dataZoom window. When defaultStartDate/defaultEndDate are
  // provided (aligned to the shortest common time range across sibling
  // panels), the dataZoom initializes to the percentage covering that window
  // inside this stock's full rows; otherwise the full range is shown.
  const dataZoomRange = useMemo<{ start: number; end: number }>(() => {
    let startIdx = 0;
    let endIdx = allRows.length - 1;
    if (defaultStartDate) {
      const idx = allRows.findIndex((r) => r.date >= defaultStartDate);
      if (idx >= 0) startIdx = idx;
    }
    if (defaultEndDate) {
      for (let i = allRows.length - 1; i >= 0; i--) {
        if (allRows[i].date <= defaultEndDate) {
          endIdx = i;
          break;
        }
      }
    }
    if (startIdx > endIdx) {
      startIdx = 0;
      endIdx = allRows.length - 1;
    }
    const n = allRows.length;
    if (n <= 1) return { start: 0, end: 100 };
    return {
      start: (startIdx / (n - 1)) * 100,
      end: (endIdx / (n - 1)) * 100,
    };
  }, [allRows, defaultStartDate, defaultEndDate]);

  // Detect whether OHLC is available — when most rows have all four
  // components, render an OHLC chart; otherwise fall back to a close line.
  const hasOhlc = useMemo(() => {
    if (allRows.length === 0) return false;
    const ohlcCount = allRows.filter(
      (r) => r.open != null && r.high != null && r.low != null && r.close != null,
    ).length;
    return ohlcCount > 0 && ohlcCount >= allRows.length * 0.5;
  }, [allRows]);

  const hasPe = useMemo(() => {
    if (allRows.length === 0) return false;
    return allRows.some((r) => r.pe != null && r.pe !== 0);
  }, [allRows]);

  const subtitle = hasOhlc
    ? `${stock.sector_label} / ${stock.industry_label} · OHLC${ohlcMode === "percentage" ? " %" : ""} + MA5/MA20/MA60/MA120${hasPe ? " · PE" : ""}`
    : `${stock.sector_label} / ${stock.industry_label} · Close${ohlcMode === "percentage" ? " %" : ""} + MA5/MA20/MA60/MA120${hasPe ? " · PE" : ""}`;

  // AI Ask — the option lives inside OhlcChart, so the spec carries the
  // semantics (the screenshot + intro do the visual work); state tracks the
  // OHLC/percentage mode toggle.
  const aiAskChartRef = useRef<ECharts | null>(null);
  const docs = useDocs();
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      insight: insightPage,
      product: "stock-baseline",
      intro: docs.text("ui.stock.panel", {
        code: stock.code,
        name: stock.name,
        industry: stock.industry_label,
        hasOhlc,
        hasPe,
      }),
      instruments: [{ code: stock.code, name: stock.name, assetClass: "stock" }],
      series: compactDefined([
        docs.seriesEntry("ui.stock.panel", hasOhlc ? "ohlc" : "close"),
        docs.seriesEntry("ui.stock.panel", "ma5"),
        docs.seriesEntry("ui.stock.panel", "ma20"),
        docs.seriesEntry("ui.stock.panel", "ma60"),
        docs.seriesEntry("ui.stock.panel", "ma120"),
        docs.seriesEntry("ui.stock.panel", "amt"),
        ...(hasPe ? [docs.seriesEntry("ui.stock.panel", "pe")] : []),
        docs.seriesEntry("ui.stock.panel", "dividend"),
      ]),
      state: { mode: ohlcMode },
      notes: docs.notes("ui.stock.panel"),
    }),
    [docs, stock.code, stock.name, stock.industry_label, ohlcMode, hasOhlc, hasPe, insightPage],
  );
  const aiAskAddon = useAiAskAddon({
    title: `${stock.code} · ${stock.name}`,
    subtitle,
    spec: aiAskSpec,
    getInstance: () => aiAskChartRef.current,
  });

  // Dynamic card height: the ONE open expansion panel grows the card so
  // its content fits inside the parent box (the panels are exclusive —
  // never summed).
  const cardHeight =
    BASE_CARD_HEIGHT + (openPanel ? EXPANSION_PANEL_GROW[openPanel] : 0);

  return (
    <ChartCard
      title={`${stock.code} · ${stock.name}`}
      subtitle={subtitle}
      titleAddon={aiAskAddon}
      action={
        <Stack direction="row" spacing={0.5} alignItems="center" flexWrap="wrap" useFlexGap>
          <OhlcModeToggle value={ohlcMode} onChange={setOhlcMode} />
          <ReturnBadges stock={stock} />
        </Stack>
      }
      height={cardHeight}
    >
      <Box sx={{ width: "100%" }}>
        <OhlcChart
          rows={allRows}
          ohlcMode={ohlcMode}
          height={250}
          dividends={stock.dividends}
          dataZoomStart={dataZoomRange.start}
          dataZoomEnd={dataZoomRange.end}
          onDateClick={onDateClick}
          onChartReady={(c) => {
            aiAskChartRef.current = c;
          }}
        />
        <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, flexWrap: "wrap" }}>
          <Button
            size="small"
            variant="outlined"
            startIcon={<BusinessIcon />}
            onClick={() => togglePanel("issuer")}
            sx={{ fontSize: "0.7rem", textTransform: "none", mt: 0.5 }}
          >
            {issuerOpen ? "Hide Issuer" : "Issuer"}
          </Button>
          {issuerOpen && (
            <RefreshButton
              onClick={handleIssuerRefresh}
              loading={issuerLoading}
              size="tiny"
              tooltip={`Refresh issuer for ${stock.code}`}
            />
          )}
          <Button
            size="small"
            variant="outlined"
            startIcon={<PeopleIcon />}
            onClick={() => togglePanel("holders")}
            sx={{ fontSize: "0.7rem", textTransform: "none", mt: 0.5 }}
          >
            {holdersOpen ? "Hide Holders" : "Holders"}
          </Button>
          {holdersOpen && (
            <RefreshButton
              onClick={handleHoldersRefresh}
              loading={holdersLoading}
              size="tiny"
              tooltip={`Refresh holders for ${stock.code}`}
            />
          )}
        </Box>
        <SecIssuerPanel
          code={stock.code}
          open={issuerOpen}
          onToggle={() => togglePanel("issuer")}
          hideButton
          refreshKey={issuerRefreshKey}
          onLoadingChange={setIssuerLoading}
        />
        <SecHoldersTable
          code={stock.code}
          secType="stock"
          open={holdersOpen}
          onToggle={() => togglePanel("holders")}
          hideButton
          refreshKey={holdersRefreshKey}
          onLoadingChange={setHoldersLoading}
        />
        {allRows.length < 40 && (
          <Alert severity="info" sx={{ mt: 0.5, py: 0.25 }} icon={false}>
            Insufficient data ({allRows.length} rows).
          </Alert>
        )}
      </Box>
    </ChartCard>
  );
}
