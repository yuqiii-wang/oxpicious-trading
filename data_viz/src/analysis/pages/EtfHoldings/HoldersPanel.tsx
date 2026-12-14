/**
 * HoldersPanel — who HOLDS the selected security across its periodic
 * reports (the Securities Holdings page's holders view). The who-HOLDS
 * side of the DB registry split (stats.sec_holders /
 * sec_holder_positions); the who-ISSUES side (stats.sec_issuers) lives on
 * the stock/ETF baseline panels' Issuer expansion (SecIssuerPanel).
 *
 * Data: /api/sec-holders/reports?code=… (the report dates carrying
 * holder rows) + /api/sec-holders?code=&date=… (one date's top-N holder
 * lists). Stocks contribute 前十大股东 (前十名股东 + the 无限售 float
 * list); ETFs contribute 前十名基金份额持有人.
 *
 * Rendering:
 *   • Date switcher — NavToggleGroup of report dates (newest preselected).
 *   • Holder composition chart — per REPORT DATE, one stacked bar of
 *     the holder-type mix (fund_manager / broker / … / state /
 *     individual), segment = Σ hold_ratio_pct of that type's holders.
 *     One color per holder type (GROUP_MAJOR_COLORS-family ramp), so a
 *     holder class keeps its color across dates.
 *   • The selected date's top-10 table — rank / holder (+ type chip +
 *     nature verbatim) / shares / ratio; the security itself
 *     (is_self: 公司本身 / 回购专户) gets a highlighted chip.
 */
import { useEffect, useMemo, useState } from "react";
import { Alert, Box, Chip, Stack, Table, TableBody, TableCell,
  TableContainer, TableHead, TableRow, Typography } from "@mui/material";
import ChartCard from "@/shared/components/ChartCard";
import RefreshButton from "@/components/RefreshButton";
import NavToggleGroup from "@/shared/components/sec-classification/NavToggleGroup";
import type { NavToggleOption } from "@/shared/components/sec-classification/NavToggleGroup";
import {
  BaseChart,
  baseChartOption,
  commonTooltip,
  useChartThemeMode,
} from "@/shared/charts/base-chart";
import { fetchSecHolders, fetchSecHolderReports } from "@/lib/api-client";
import { axisColors, commonGrid } from "@/theme/chart-palette";
import type { ThemeMode } from "@/store/filters";
import type { EChartsOption } from "echarts";
import type {
  HoldersResponse,
  HolderReportsResponse,
  HolderRow,
} from "@shared/types";

/** Holder-type display order + labels (label_dim 'sec_owner_type'). */
const HOLDER_TYPE_ORDER: { type: number; label: string }[] = [
  { type: 8, label: "State" },          // state (汇金/证金…)
  { type: 0, label: "Fund mgr" },       // fund_manager
  { type: 7, label: "Fund" },           // fund product/plan
  { type: 3, label: "Insurance" },
  { type: 4, label: "Bank" },
  { type: 1, label: "Broker" },
  { type: 2, label: "Asset mgmt" },
  { type: 5, label: "Company" },        // 公司本身 / corporates
  { type: 9, label: "Individual" },
  { type: 6, label: "Other" },
];

/** Stable color per holder type (one hue family per class, muted). */
const HOLDER_TYPE_COLORS: Record<number, string> = {
  8: "#c9a227",   // state — gold (汇金 gold)
  0: "#4472c4",   // fund manager — blue
  7: "#7fa6d9",   // fund product — lighter blue
  3: "#70ad47",   // insurance — green
  4: "#9e5fc1",   // bank — purple
  1: "#e07b39",   // broker — orange
  2: "#5fb3a1",   // asset manager — teal
  5: "#8c8c8c",   // company — grey
  9: "#d94f70",   // individual — red
  6: "#b3b3b3",   // other — light grey
};

/** Sub-type labels for `label_dim` domain `sec_owner_sub_type` (the
 *  state-owned refinement — rows carry it only when state-owned). */
const HOLDER_SUB_TYPE_LABELS: Record<number, string> = {
  0: "State fund",
  1: "State ins",
  2: "State bank",
  3: "State broker",
  4: "State fund mgr",
  5: "State asset mgmt",
  6: "State co.",
};

/** Sub-type chip color — the whole vocabulary is the state family. */
const HOLDER_SUB_TYPE_COLOR = "#c9a227";

const FMT = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });

interface Props {
  code: string;
  name?: string;
  /** nav.secType — only "stock" and "etf" reach this panel. */
  secType: string;
}

export default function HoldersPanel({ code, name, secType }: Props) {
  const themeMode = useChartThemeMode();
  const [reports, setReports] = useState<HolderReportsResponse | null>(null);
  // Every report date's holders payload — the mix chart plots the FULL
  // history; the table reads the selected date's entry. Report counts
  // per code are small (≤ ~15), so parallel one-request-per-date is fine.
  const [byDate, setByDate] = useState<Record<string, HoldersResponse>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  // Fetch the report-date index, then every date's rows in parallel.
  useEffect(() => {
    if (!code) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setByDate({});
    (async () => {
      try {
        const reps = await fetchSecHolderReports(code);
        if (cancelled) return;
        setReports(reps);
        const dates = reps.reports.map((r) => r.report_date);
        setSelectedDate(dates[0] ?? null);
        if (dates.length === 0) return;
        const payloads = await Promise.all(
          dates.map((d) => fetchSecHolders(code, d)),
        );
        if (cancelled) return;
        const map: Record<string, HoldersResponse> = {};
        dates.forEach((d, i) => { map[d] = payloads[i]; });
        setByDate(map);
      } catch (e) {
        if (!cancelled) setError(String(e));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [code, refreshKey]);

  const reportDates = useMemo(
    () => reports?.reports.map((r) => r.report_date) ?? [],
    [reports],
  );

  // The full-list rows of the selected date (list_type 0 = the primary
  // shareholder_full / fund_holder list; 1 = the float supplement).
  const primaryRows = useMemo(() => {
    const selected = selectedDate ? byDate[selectedDate] : undefined;
    if (!selected) return [];
    const full = selected.groups.find((g) => g.list_type === 0);
    return full?.rows ?? selected.groups[0]?.rows ?? [];
  }, [byDate, selectedDate]);

  // Ownership composition PER REPORT DATE: Σ hold_ratio_pct by holder type.
  const composition = useMemo(() => {
    const mixes = reportDates
      .filter((d) => byDate[d])
      .map((d) => buildTypeMix(d, byDate[d]));
    return mixes.length > 0 ? mixes : null;
  }, [byDate, reportDates]);

  const option = useMemo<EChartsOption | null>(() => {
    if (!composition) return null;
    return buildHoldersOption(composition, themeMode);
  }, [composition, themeMode]);

  const dateOptions: NavToggleOption<string>[] = reportDates.map((d) => ({
    value: d,
    label: d,
  }));

  const empty = !loading && !error && reportDates.length === 0;

  return (
    <Stack spacing={2}>
      {dateOptions.length > 1 && (
        <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
          <Typography variant="caption" color="text.secondary">
            Report date
          </Typography>
          <NavToggleGroup
            value={selectedDate}
            options={dateOptions}
            onChange={(d) => setSelectedDate(d)}
            ariaLabel="report date"
          />
        </Box>
      )}

      <ChartCard
        title="Holder mix"
        subtitle={
          name
            ? `${name} (${code}) — holder types by report date`
            : `${code} — holder types by report date`
        }
        action={
          <RefreshButton size="tiny" onClick={() => setRefreshKey((k) => k + 1)} />
        }
      >
        <BaseChart
          loading={loading}
          error={error ? `Failed to load holders: ${error}` : null}
          option={option}
          emptyText="No holder rows for this security yet — the holders downloaders + builds.financial_report fill this."
          height={300}
        />
      </ChartCard>

      {selectedDate && primaryRows.length > 0 && (
        <HolderTable rows={primaryRows} date={selectedDate} secType={secType} />
      )}

      {empty && (
        <Alert severity="info" icon={false}>
          No holder data for {code} yet.
        </Alert>
      )}
    </Stack>
  );
}

/** The selected date's top-10 table (rank / holder / nature / shares / ratio). */
function HolderTable({ rows, date, secType }: {
  rows: HolderRow[]; date: string; secType: string;
}) {
  const sharesHeader = secType === "etf" ? "Held units (份)" : "Held shares (股)";
  const showSubType = rows.some((r) => r.holder_sub_type != null);
  return (
    <ChartCard
      title="Top holders"
      subtitle={`as of ${date} — printed rank order`}
    >
      <TableContainer sx={{ maxHeight: 420 }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell align="right">#</TableCell>
              <TableCell>Holder</TableCell>
              <TableCell>Type</TableCell>
              {showSubType && <TableCell>Sub type</TableCell>}
              <TableCell>Nature (report)</TableCell>
              <TableCell align="right">{sharesHeader}</TableCell>
              <TableCell align="right">Ratio %</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((r) => {
              const subLabel = r.holder_sub_type != null
                ? (HOLDER_SUB_TYPE_LABELS[r.holder_sub_type]
                  ?? r.holder_sub_type_label)
                : null;
              return (
                <TableRow key={`${r.rank}-${r.holder_name}`} hover>
                  <TableCell align="right">{r.rank}</TableCell>
                  <TableCell>
                    <Stack direction="row" spacing={0.5} alignItems="center">
                      <span>{r.holder_name}</span>
                      {r.is_self && (
                        <Chip label="公司本身" size="small" color="warning" sx={{ height: 18, fontSize: "0.65rem" }} />
                      )}
                    </Stack>
                  </TableCell>
                  <TableCell>
                    {r.holder_type_label ? (
                      <Chip
                        label={r.holder_type_label}
                        size="small"
                        sx={{
                          height: 20,
                          fontSize: "0.7rem",
                          bgcolor: r.holder_type != null
                            ? `${HOLDER_TYPE_COLORS[r.holder_type] ?? "#b3b3b3"}33`
                            : undefined,
                        }}
                      />
                    ) : "—"}
                  </TableCell>
                  {showSubType && (
                    <TableCell>
                      {subLabel ? (
                        <Chip
                          label={subLabel}
                          size="small"
                          sx={{
                            height: 20,
                            fontSize: "0.7rem",
                            bgcolor: `${HOLDER_SUB_TYPE_COLOR}33`,
                          }}
                        />
                      ) : "—"}
                    </TableCell>
                  )}
                  <TableCell>{r.holder_nature ?? "—"}</TableCell>
                  <TableCell align="right">
                    {r.hold_shares == null ? "—" : FMT.format(r.hold_shares)}
                  </TableCell>
                  <TableCell align="right">
                    {r.hold_ratio_pct == null ? "—" : `${r.hold_ratio_pct}%`}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </TableContainer>
    </ChartCard>
  );
}

// ---------------------------------------------------------------------------
// option builders (pure)
// ---------------------------------------------------------------------------

/** One report date's holder-class mix. */
interface DateTypeMix {
  date: string;
  /** Σ ratio by holder_type (only types present). */
  mix: { type: number; label: string; pct: number }[];
}

function buildTypeMix(date: string, holders: HoldersResponse): DateTypeMix {
  const full = holders.groups.find((g) => g.list_type === 0)
    ?? holders.groups[0];
  const byType = new Map<number, number>();
  for (const r of full?.rows ?? []) {
    if (r.holder_type == null || r.hold_ratio_pct == null) continue;
    byType.set(r.holder_type, (byType.get(r.holder_type) ?? 0) + r.hold_ratio_pct);
  }
  const mix = HOLDER_TYPE_ORDER
    .filter(({ type }) => byType.has(type))
    .map(({ type, label }) => ({ type, label, pct: byType.get(type) ?? 0 }));
  return { date, mix };
}

function buildHoldersOption(dates: DateTypeMix[], mode: ThemeMode): EChartsOption {
  const c = axisColors(mode);
  // Series = one per holder class, one stacked segment per date.
  const allTypes = [...new Set(dates.flatMap((d) => d.mix.map((m) => m.type)))]
    .sort((a, b) => {
      const ia = HOLDER_TYPE_ORDER.findIndex((h) => h.type === a);
      const ib = HOLDER_TYPE_ORDER.findIndex((h) => h.type === b);
      return ia - ib;
    });
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 30 }),
    legend: null,
    tooltip: commonTooltip(mode, {
      trigger: "axis",
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const rows = (list as { seriesName?: string; value?: number }[])
          .filter((p) => p.value != null && p.value > 0)
          .map((p) => `${p.seriesName}: ${p.value}%`);
        return rows.length > 0 ? rows.join("<br/>") : "—";
      },
    }),
    xAxis: {
      type: "category",
      data: dates.map((d) => d.date),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 10 },
    },
    yAxis: {
      type: "value",
      max: 100,
      axisLabel: { color: c.textColor, fontSize: 9, formatter: "{value}%" },
      splitLine: { lineStyle: { color: c.splitLineColor } },
    },
    series: allTypes.map((type) => ({
      name: HOLDER_TYPE_ORDER.find((h) => h.type === type)?.label ?? String(type),
      type: "bar" as const,
      stack: "owners",
      barWidth: "45%",
      itemStyle: { color: HOLDER_TYPE_COLORS[type] ?? "#b3b3b3" },
      data: dates.map((d) => {
        const seg = d.mix.find((m) => m.type === type);
        return seg ? Number(seg.pct.toFixed(2)) : 0;
      }),
    })),
  });
}
