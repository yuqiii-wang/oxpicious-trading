/**
 * PBoC OMA news-marker strip
 *   Narrow 1-dim horizontal scatter: one marker per announcement date,
 *   coloured by type. Hover shows title tooltip; click expands content
 *   below; clicking another marker switches the expanded content.
 *
 * The Macro page's CN-region policy-notices timeline (stats.pboc_oma — the
 * infrequent notices: tool introductions, primary-dealer lists, rate
 * changes; the daily transaction bulletins are already parsed into the
 * operation tables). Moved verbatim from the Debt page (2026-12-04,
 * user-directed "study what is more for debt vs for cn macro, the split
 * some into cn macro"): the notices are what the PBoC DOES — the `cn
 * macro` head tag of stats.pboc_oma — so the strip belongs to the Macro
 * page's CN region, not the market-side Debt page. Fetches its own data
 * (GET /api/debt/oma) with a plot-level refresh; no ECharts, so it joins no
 * connect group.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Box,
  Chip,
  CircularProgress,
  Link,
  Stack,
  Typography,
} from "@mui/material";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import ChartCard from "@/shared/components/ChartCard";
import RefreshButton from "@/components/RefreshButton";
import { fetchPbocOmaAnnouncements, invalidateCacheForUrl } from "@/lib/api-client";
import { useChartThemeMode } from "@/shared/charts/base-chart";
import { fmtDate } from "@/shared/datetime";
import type { PbocOmaResponse } from "@shared/types";
import { MUTED_PALETTE } from "@/theme/chart-palette";
import DateEventStrip, { type DateEvent } from "@/shared/components/date-events/DateEventStrip";

const OMA_TYPE_META: Record<string, { label: string; color: string }> = {
  central_bank_bill:     { label: "Central bank bill",    color: MUTED_PALETTE[2] },
  overnight_reverse_repo:{ label: "Overnight rev-repo",   color: MUTED_PALETTE[1] },
  outright_repo:         { label: "Outright repo",        color: MUTED_PALETTE[3] },
  interest_rate:         { label: "Interest rate",        color: MUTED_PALETTE[6] },
  mlf:                   { label: "MLF",                  color: MUTED_PALETTE[5] },
  tool_introduction:     { label: "Tool introduction",    color: MUTED_PALETTE[4] },
  other:                 { label: "Other",                color: MUTED_PALETTE[7] },
};

function omaTypeLabel(t: string): string {
  return OMA_TYPE_META[t]?.label ?? t;
}
function omaTypeColor(t: string): string {
  return OMA_TYPE_META[t]?.color ?? MUTED_PALETTE[7];
}

interface OmaNewsPanelProps {
  /** Min/max dates from the page's daily payload — used to align the OMA
   *  strip's x-axis range with the chart panels. */
  minDate: string;
  maxDate: string;
}

export default function OmaNewsPanel({ minDate, maxDate }: OmaNewsPanelProps) {
  const themeMode = useChartThemeMode();
  const [omaData, setOmaData] = useState<PbocOmaResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  // Plot-level refresh key — bumped by the refresh button to force a cache
  // bypass + refetch of the OMA announcements strip.
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchPbocOmaAnnouncements()
      .then((d) => {
        if (cancelled) return;
        setOmaData(d);
        // Default-select the latest announcement so the content panel is
        // populated on first load.
        setSelectedIdx(d.rows.length > 0 ? d.rows.length - 1 : null);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        setLoading(false);
      });
    return () => { cancelled = true; };
  }, [refreshKey]);

  const handleRefresh = useCallback(() => {
    // /api/debt/oma has no date in response → version check is
    // skipped, so just removing the cache entry forces a fresh fetch.
    invalidateCacheForUrl("/api/debt/oma");
    setRefreshKey((k) => k + 1);
  }, []);

  // Strip events — one marker per announcement, colored/grouped by type.
  // id = row index, resolved back through onEventClick to setSelectedIdx.
  const omaEvents = useMemo<DateEvent[]>(() => {
    return (omaData?.rows ?? []).map((row, idx) => ({
      date: row.date,
      id: idx,
      type: row.type,
      title: row.title,
      detail: row.keywords ?? undefined,
    }));
  }, [omaData]);

  const handleMarkerClick = useCallback((e: DateEvent) => {
    setSelectedIdx(Number(e.id));
  }, []);

  const selectedRow = selectedIdx != null && omaData ? omaData.rows[selectedIdx] ?? null : null;

  return (
    <ChartCard
      title="PBoC Open Market Announcements (公开市场业务公告)"
      subtitle="Policy notices timeline — hover for title, click marker to expand content below"
      height={undefined}
      action={
        <RefreshButton
          onClick={handleRefresh}
          loading={loading}
          size="tiny"
          tooltip="Refresh PBoC OMA announcements"
        />
      }
    >
      {loading && (
        <Box sx={{ display: "flex", justifyContent: "center", py: 1 }}>
          <CircularProgress size={24} />
        </Box>
      )}
      {error && (
        <Alert severity="error" sx={{ mb: 1 }}>
          Failed to load OMA announcements: {error}
        </Alert>
      )}
      {!loading && !error && omaData && omaData.rows.length > 0 && (
        <>
          <DateEventStrip
            events={omaEvents}
            typeMeta={OMA_TYPE_META}
            minDate={minDate}
            maxDate={maxDate}
            selectedId={selectedIdx}
            onEventClick={handleMarkerClick}
            height={100}
          />
          {/* Collapsible content panel for the selected announcement */}
          {selectedRow && (
            <Accordion
              sx={{
                mt: 0.5,
                borderRadius: 1,
                bgcolor: themeMode === "dark" ? "rgba(255,255,255,0.04)" : "rgba(0,0,0,0.03)",
                border: "1px solid",
                borderColor: themeMode === "dark" ? "rgba(255,255,255,0.08)" : "rgba(0,0,0,0.08)",
                "&:before": {
                  display: "none", // Remove default border
                },
              }}
            >
              <AccordionSummary
                expandIcon={<ExpandMoreIcon sx={{ fontSize: 16 }} />}
                sx={{
                  minHeight: 40,
                  padding: "8px 12px",
                  "&.Mui-expanded": {
                    minHeight: 40,
                  },
                }}
              >
                <Stack direction="row" spacing={1} alignItems="center" sx={{ flexWrap: "wrap", gap: 1, flex: 1 }}>
                  <Chip
                    size="small"
                    label={omaTypeLabel(selectedRow.type)}
                    sx={{
                      fontSize: "0.7rem",
                      height: 20,
                      bgcolor: omaTypeColor(selectedRow.type),
                      color: "#fff",
                    }}
                  />
                  <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem" }}>
                    {fmtDate(selectedRow.date)}
                  </Typography>
                  {selectedRow.keywords && (
                    <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.65rem", opacity: 0.7 }}>
                      keywords: {selectedRow.keywords}
                    </Typography>
                  )}
                  <Typography variant="subtitle2" sx={{ fontWeight: 600, fontSize: "0.85rem", flex: 1, ml: 1 }}>
                    {selectedRow.title}
                  </Typography>
                  {selectedRow.detail_url && (
                    <Link
                      href={selectedRow.detail_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      sx={{ fontSize: "0.7rem" }}
                    >
                      source ↗
                    </Link>
                  )}
                </Stack>
              </AccordionSummary>
              <AccordionDetails sx={{ padding: "0 12px 12px" }}>
                <Box
                  component="pre"
                  sx={{
                    m: 0,
                    whiteSpace: "pre-wrap",
                    wordBreak: "break-word",
                    fontFamily: "inherit",
                    fontSize: "0.78rem",
                    lineHeight: 1.55,
                    color: themeMode === "dark" ? "rgba(255,255,255,0.82)" : "rgba(0,0,0,0.78)",
                    maxHeight: 320,
                    overflowY: "auto",
                  }}
                >
                  {selectedRow.content}
                </Box>
              </AccordionDetails>
            </Accordion>
          )}
        </>
      )}
      {!loading && !error && omaData && omaData.rows.length === 0 && (
        <Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>
          No OMA announcements available.
        </Typography>
      )}
    </ChartCard>
  );
}
