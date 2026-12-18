/**
 * Rise/Fall Asymmetry — composite analysis page
 * (/analysis/composites/rise-fall-asymmetry).
 *
 * Layout (data-centric; every sentence lives in a tooltip or comment):
 *   1. controls — sec_type toggle · code search · window · refresh
 *   2. universe snapshot table — each code's LATEST gauges of the
 *      sec_type (server-paginated 20/page; row click sets the focus)
 *   3. focus-security section — latest-gauge chips row, the close curve
 *      segmented by the zigzag legs with relief markers, the selected
 *      gauge's time series, and the window's legs table.
 *
 * nature map (ui-data-rendering): the close+legs chart is a time series
 * + events; the gauge chart is a time series of one history-stat ratio;
 * the chips row is KPIs; both tables are cross-sectional snapshots /
 * episode lists.
 */
import { useEffect, useMemo, useState } from "react";
import {
  Box,
  CircularProgress,
  IconButton,
  Tooltip,
  Typography,
} from "@mui/material";
import RefreshIcon from "@mui/icons-material/Refresh";
import {
  fetchRiseFallClose,
  fetchRiseFallCodes,
  fetchRiseFallDaily,
  fetchRiseFallLegs,
  fetchRiseFallReliefs,
} from "@/lib/api-client";
import type {
  RiseFallClosePoint,
  RiseFallCodeRow,
  RiseFallDailyRow,
  RiseFallLegRow,
  RiseFallReliefRow,
  RiseFallSecType,
} from "@shared/types";
import CodeSearchBar from "@/components/CodeSearchBar";
import ExpandedTable from "@/shared/components/ExpandedTable";
import type { ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import { InfoMark } from "@/shared/components/description/InfoMark";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import NavToggleGroup from "@/shared/components/sec-classification/NavToggleGroup";
import type { NavToggleOption } from "@/shared/components/sec-classification/NavToggleGroup";
import { buildRiseFallLegsChartOption } from "./chartOption/legsChartOption";
import { buildRiseFallGaugeChartOption } from "./chartOption/gaugeChartOption";
import { useRiseFallRefresh } from "./useRiseFallRefresh";
import {
  GAUGE_METRICS,
  ONR_HINT,
  RELIEF_EARLY_HINT,
  RELIEF_STATE_COLORS,
  RELIEF_STATE_HINTS,
  SPEED_STATE_COLORS,
  SPEED_STATE_HINTS,
  WINDOW_OPTIONS,
} from "./constants";
import type { GaugeMetricDef, RiseFallWindowDays } from "./constants";

const SEC_TYPE_OPTIONS: NavToggleOption<RiseFallSecType>[] = [
  { value: "index", label: "Index" },
  { value: "etf", label: "ETF" },
  { value: "stock", label: "Stock" },
];

function fmt(v: number | null | undefined, digits = 2): string {
  return v == null || !Number.isFinite(v) ? "—" : v.toFixed(digits);
}

/** One KPI chip — label, value, optional percentile suffix and a
 *  colored state dot; the metric's semantics ride the tooltip. */
function GaugeChip(props: {
  label: string;
  value: string;
  pct?: number | null;
  hint: string;
  stateColor?: string;
  stateHint?: string;
  stateLabel?: string | null;
}) {
  const { label, value, pct, hint, stateColor, stateHint, stateLabel } = props;
  const chip = (
    <Tooltip
      title={
        <>
          {hint}
          {stateHint ? (
            <br />
          ) : null}
          {stateHint ?? ""}
        </>
      }
      arrow
    >
      <Box
        sx={{
          display: "inline-flex",
          alignItems: "center",
          gap: 0.75,
          px: 1.25,
          py: 0.5,
          border: "1px solid",
          borderColor: "divider",
          borderRadius: 1,
          bgcolor: "background.paper",
        }}
      >
        {stateColor ? (
          <Tooltip title={stateHint ?? ""} arrow>
            <Box
              sx={{
                width: 9,
                height: 9,
                borderRadius: "50%",
                bgcolor: stateColor,
                flexShrink: 0,
              }}
            />
          </Tooltip>
        ) : null}
        <Typography variant="caption" color="text.secondary">
          {label}
        </Typography>
        <Typography variant="body2" sx={{ fontWeight: 600, fontFamily: "monospace" }}>
          {value}
        </Typography>
        {pct != null && Number.isFinite(pct) ? (
          <Typography variant="caption" color="text.secondary">
            p{(pct * 100).toFixed(0)}
          </Typography>
        ) : null}
        {stateLabel ? (
          <Typography variant="caption" color="text.secondary">
            {stateLabel}
          </Typography>
        ) : null}
      </Box>
    </Tooltip>
  );
  return chip;
}

export default function RiseFallAsymmetryPage() {
  const themeMode = useChartThemeMode();

  // ---- Selection state ---------------------------------------------------
  const [secType, setSecType] = useState<RiseFallSecType>("index");
  const [focusCode, setFocusCode] = useState<string | null>(null);
  const [windowDays, setWindowDays] = useState<RiseFallWindowDays>(504);
  const [metricKey, setMetricKey] = useState<string>("speed_ratio");
  const metric: GaugeMetricDef =
    GAUGE_METRICS.find((m) => m.key === metricKey) ?? GAUGE_METRICS[0];

  // ---- Universe snapshot (server-paginated 20/page) ----------------------
  const [page, setPage] = useState(1);
  const [codes, setCodes] = useState<RiseFallCodeRow[]>([]);
  const [total, setTotal] = useState(0);
  const [codesLoading, setCodesLoading] = useState(false);
  const [codesError, setCodesError] = useState<string | null>(null);
  const pageSize = 20;

  const { refreshing, refreshError, refreshTick, handleRefresh, tryAutoRun } =
    useRiseFallRefresh(secType, focusCode ? [focusCode] : []);

  useEffect(() => {
    let cancelled = false;
    setCodesLoading(true);
    setCodesError(null);
    fetchRiseFallCodes(secType, page, pageSize)
      .then((resp) => {
        if (cancelled) return;
        setCodes(resp.codes);
        setTotal(resp.total);
      })
      .catch((e) => {
        if (!cancelled) setCodesError(String(e));
      })
      .finally(() => {
        if (!cancelled) setCodesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [secType, page, pageSize, refreshTick]);

  // ---- Focus-security data (close + legs + reliefs + gauges) -------------
  const [daily, setDaily] = useState<RiseFallDailyRow[]>([]);
  const [legs, setLegs] = useState<RiseFallLegRow[]>([]);
  const [reliefs, setReliefs] = useState<RiseFallReliefRow[]>([]);
  const [close, setClose] = useState<RiseFallClosePoint[]>([]);
  const [focusLoading, setFocusLoading] = useState(false);
  const [focusError, setFocusError] = useState<string | null>(null);

  useEffect(() => {
    if (!focusCode) return;
    let cancelled = false;
    setFocusLoading(true);
    setFocusError(null);
    Promise.all([
      fetchRiseFallDaily(secType, focusCode, windowDays),
      fetchRiseFallLegs(secType, focusCode, windowDays),
      fetchRiseFallReliefs(secType, focusCode, windowDays),
      fetchRiseFallClose(secType, focusCode, windowDays),
    ])
      .then(([d, l, r, c]) => {
        if (cancelled) return;
        setDaily(d.daily);
        setLegs(l.legs);
        setReliefs(r.reliefs);
        setClose(c.close);
        if (d.daily.length === 0) {
          // No materialized rows — auto-run the pipeline once for this
          // security (the industry-corr auto-run pattern).
          tryAutoRun(`${secType}|${focusCode}`);
        }
      })
      .catch((e) => {
        if (!cancelled) setFocusError(String(e));
      })
      .finally(() => {
        if (!cancelled) setFocusLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [focusCode, secType, windowDays, refreshTick, tryAutoRun]);

  const latest = daily.length > 0 ? daily[daily.length - 1] : null;
  const latestDate = close.length > 0 ? close[close.length - 1].date : null;
  const focusName =
    codes.find((c) => c.code === focusCode)?.sec_name ?? null;

  // ---- Charts -------------------------------------------------------------
  const legsOption = useMemo(
    () =>
      close.length > 0
        ? buildRiseFallLegsChartOption(close, legs, reliefs, themeMode)
        : null,
    [close, legs, reliefs, themeMode],
  );
  const gaugeOption = useMemo(
    () =>
      daily.length > 0
        ? buildRiseFallGaugeChartOption(daily, metric, themeMode)
        : null,
    [daily, metric, themeMode],
  );

  // ---- Legs table columns -------------------------------------------------
  const legColumns: ExpandedTableColumn<RiseFallLegRow>[] = [
    { key: "start_date", label: "Start", render: (r) => r.start_date, width: 92 },
    { key: "end_date", label: "End", render: (r) => r.end_date, width: 92 },
    {
      key: "side_label",
      label: "Side",
      render: (r) => (
        <Typography
          variant="body2"
          sx={{ color: r.side === 0 ? "var(--chart-up)" : "var(--chart-down)" }}
        >
          {r.side_label}
        </Typography>
      ),
      width: 52,
    },
    { key: "days", label: "Days", align: "right", render: (r) => String(r.days), width: 56 },
    {
      key: "chg_pct",
      label: "Chg %",
      align: "right",
      render: (r) => fmt(r.chg_pct, 2),
      width: 68,
    },
    {
      key: "speed_bp",
      label: "Speed bp/d",
      align: "right",
      render: (r) => fmt(r.speed_bp, 1),
      width: 86,
    },
    { key: "relief_count", label: "Reliefs", align: "right", render: (r) => String(r.relief_count), width: 62 },
    {
      key: "retracement_frac",
      label: "Retrace",
      align: "right",
      render: (r) => fmt(r.retracement_frac, 2),
      width: 68,
    },
    {
      key: "mae_pct",
      label: "MAE %",
      align: "right",
      render: (r) => fmt(r.mae_pct, 2),
      width: 68,
    },
    {
      key: "confirm_date",
      label: "Confirmed",
      render: (r) => r.confirm_date ?? "open",
      width: 92,
    },
  ];

  // ---- Universe table columns --------------------------------------------
  const codeColumns: ExpandedTableColumn<RiseFallCodeRow>[] = [
    { key: "code", label: "Code", render: (r) => r.code, width: 84 },
    {
      key: "sec_name",
      label: "Name",
      render: (r) => r.sec_name ?? "—",
      width: 170,
    },
    { key: "date", label: "As of", render: (r) => r.date, width: 92 },
    {
      key: "speed_ratio",
      label: "Speed",
      align: "right",
      render: (r) => (
        <Box sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}>
          {r.speed_state != null ? (
            <Tooltip title={SPEED_STATE_HINTS[r.speed_state] ?? ""} arrow>
              <Box
                sx={{
                  width: 8,
                  height: 8,
                  borderRadius: "50%",
                  bgcolor: SPEED_STATE_COLORS[r.speed_state],
                }}
              />
            </Tooltip>
          ) : null}
          {fmt(r.speed_ratio)}
        </Box>
      ),
      width: 76,
    },
    {
      key: "dur_ratio",
      label: "Dur",
      align: "right",
      render: (r) => fmt(r.dur_ratio),
      width: 56,
    },
    {
      key: "relief_rate",
      label: "Relief/fall",
      align: "right",
      render: (r) => fmt(r.relief_rate),
      width: 78,
    },
    {
      key: "retracement_frac",
      label: "Retrace",
      align: "right",
      render: (r) => (
        <Box sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}>
          {r.relief_state != null ? (
            <Tooltip title={RELIEF_STATE_HINTS[r.relief_state] ?? ""} arrow>
              <Box
                sx={{
                  width: 8,
                  height: 8,
                  borderRadius: "50%",
                  bgcolor: RELIEF_STATE_COLORS[r.relief_state],
                }}
              />
            </Tooltip>
          ) : null}
          {fmt(r.retracement_frac)}
        </Box>
      ),
      width: 76,
    },
    {
      key: "gap_ratio",
      label: "Gap",
      align: "right",
      render: (r) => fmt(r.gap_ratio),
      width: 56,
    },
    {
      key: "updown_ratio",
      label: "Up/dn",
      align: "right",
      render: (r) => fmt(r.updown_ratio),
      width: 60,
    },
    {
      key: "var_up_share",
      label: "VarUp",
      align: "right",
      render: (r) => fmt(r.var_up_share),
      width: 60,
    },
    {
      key: "skew",
      label: "Skew",
      align: "right",
      render: (r) => fmt(r.skew),
      width: 56,
    },
    {
      key: "legs",
      label: "Legs u/d",
      align: "right",
      render: (r) =>
        r.n_rise_legs != null && r.n_fall_legs != null
          ? `${r.n_rise_legs}/${r.n_fall_legs}`
          : "—",
      width: 66,
    },
  ];

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <Box>
      <Typography variant="h5" sx={{ fontWeight: 700, mb: 0.5 }}>
        Rise/Fall Asymmetry
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        {focusCode
          ? `${focusCode}${focusName ? ` · ${focusName}` : ""}${latestDate ? ` · through ${latestDate}` : ""}`
          : "How fast a security rises vs falls, and how many relief rallies the falls carry."}
      </Typography>

      {/* ---- controls ---- */}
      <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mb: 1.5, flexWrap: "wrap" }}>
        <NavToggleGroup
          value={secType}
          options={SEC_TYPE_OPTIONS}
          onChange={(v) => {
            setSecType(v);
            setPage(1);
          }}
          ariaLabel="sec type"
        />
        <CodeSearchBar
          activeCode={focusCode}
          onSearch={(code) => setFocusCode(code)}
          onClear={() => {
            setFocusCode(null);
          }}
          placeholder="Focus code…"
        />
        <NavToggleGroup
          value={String(windowDays)}
          options={WINDOW_OPTIONS.map((w) => ({
            value: String(w.days),
            label: w.label,
          }))}
          onChange={(v) => setWindowDays(Number(v) as RiseFallWindowDays)}
          ariaLabel="window"
        />
        <Box sx={{ flex: 1 }} />
        {(refreshing || codesLoading || focusLoading) && (
          <CircularProgress size={18} />
        )}
        <Tooltip
          title={
            focusCode
              ? `Recompute the rise/fall build for ${focusCode}`
              : "Refetch (pick a security first to recompute)"
          }
          arrow
        >
          <span>
            <IconButton
              size="small"
              onClick={() => void handleRefresh()}
              disabled={!focusCode && !codesLoading}
            >
              <RefreshIcon fontSize="small" />
            </IconButton>
          </span>
        </Tooltip>
      </Box>
      {refreshError ? (
        <Typography variant="caption" color="error" sx={{ display: "block", mb: 1 }}>
          {refreshError}
        </Typography>
      ) : null}
      {codesError ? (
        <Typography variant="caption" color="error" sx={{ display: "block", mb: 1 }}>
          Failed to load the snapshot: {codesError}
        </Typography>
      ) : null}

      {/* ---- universe snapshot ---- */}
      <Box sx={{ display: "flex", alignItems: "center", mb: 0.5 }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
          Universe snapshot
        </Typography>
        <InfoMark
          title="Universe snapshot"
          description={
            "Each code's LATEST daily gauges of the sec_type — the " +
            "trailing-252-row window as of the code's newest row. Click a " +
            "row to open the security below. Paginated 20 per page."
          }
        />
        <Box sx={{ flex: 1 }} />
        <Typography variant="caption" color="text.secondary">
          {total} codes · page {page}/{totalPages}
        </Typography>
        <IconButton
          size="small"
          disabled={page <= 1}
          onClick={() => setPage((p) => Math.max(1, p - 1))}
        >
          ‹
        </IconButton>
        <IconButton
          size="small"
          disabled={page >= totalPages}
          onClick={() => setPage((p) => p + 1)}
        >
          ›
        </IconButton>
      </Box>
      <ExpandedTable
        columns={codeColumns}
        rows={codes}
        rowKey={(r) => r.code}
        maxHeight={320}
        onRowClick={(r) => setFocusCode(r.code)}
        selectedRowKey={focusCode}
        emptyState={
          <Typography variant="body2" color="text.secondary" sx={{ p: 2 }}>
            (no snapshot rows — run the build for this sec_type)
          </Typography>
        }
      />

      {/* ---- focus security ---- */}
      {focusCode ? (
        <Box sx={{ mt: 3 }}>
          <Box sx={{ display: "flex", alignItems: "center", mb: 1, flexWrap: "wrap", gap: 0.75 }}>
            {latest ? (
              <>
                <GaugeChip
                  label="Speed"
                  value={fmt(latest.speed_ratio)}
                  pct={latest.speed_ratio_pct_rank}
                  hint={metricHint("speed_ratio")}
                  stateColor={
                    latest.speed_state != null
                      ? SPEED_STATE_COLORS[latest.speed_state]
                      : undefined
                  }
                  stateHint={
                    latest.speed_state != null
                      ? SPEED_STATE_HINTS[latest.speed_state]
                      : undefined
                  }
                  stateLabel={latest.speed_state_label}
                />
                <GaugeChip
                  label="Dur"
                  value={fmt(latest.dur_ratio)}
                  pct={latest.dur_ratio_pct_rank}
                  hint={metricHint("dur_ratio")}
                />
                <GaugeChip
                  label="Relief/fall"
                  value={fmt(latest.relief_rate)}
                  pct={latest.relief_rate_pct_rank}
                  hint={metricHint("relief_rate")}
                />
                <GaugeChip
                  label="Retrace"
                  value={fmt(latest.retracement_frac)}
                  pct={latest.retracement_frac_pct_rank}
                  hint={metricHint("retracement_frac")}
                  stateColor={
                    latest.relief_state != null
                      ? RELIEF_STATE_COLORS[latest.relief_state]
                      : undefined
                  }
                  stateHint={
                    latest.relief_state != null
                      ? RELIEF_STATE_HINTS[latest.relief_state]
                      : undefined
                  }
                  stateLabel={latest.relief_state_label}
                />
                <GaugeChip
                  label="Relief early"
                  value={fmt(latest.relief_early_share)}
                  hint={RELIEF_EARLY_HINT}
                />
                <GaugeChip
                  label="Gap"
                  value={fmt(latest.gap_ratio)}
                  pct={latest.gap_ratio_pct_rank}
                  hint={metricHint("gap_ratio")}
                />
                <GaugeChip
                  label="VarUp"
                  value={fmt(latest.var_up_share)}
                  pct={latest.var_up_share_pct_rank}
                  hint={metricHint("var_up_share")}
                />
                <GaugeChip
                  label="Skew"
                  value={fmt(latest.skew)}
                  hint={metricHint("skew")}
                />
                <GaugeChip
                  label="Up/dn move"
                  value={fmt(latest.updown_ratio)}
                  hint={
                    "Mean up-day move / mean |down-day move| over the " +
                    "window's daily returns."
                  }
                />
                <GaugeChip label="Up days" value={fmt(latest.up_day_share)} hint={metricHint("var_up_share")} />
                <GaugeChip label="ONR share" value={fmt(latest.onr_net_share)} hint={ONR_HINT} />
                <GaugeChip
                  label="Med spd u/d"
                  value={`${fmt(latest.med_rise_speed_bp, 0)}/${fmt(latest.med_fall_speed_bp, 0)}`}
                  hint={
                    "Median rise / |fall| leg speed (bp per trading day) " +
                    "over the window's legs — speed_ratio's two medians."
                  }
                />
                <GaugeChip
                  label="Med days u/d"
                  value={`${fmt(latest.med_rise_days, 0)}/${fmt(latest.med_fall_days, 0)}`}
                  hint={
                    "Median rise / fall leg duration (trading days) over " +
                    "the window's legs."
                  }
                />
              </>
            ) : (
              <Typography variant="body2" color="text.secondary">
                (no gauge rows for {focusCode}
                {refreshing ? " — building…" : " — run the build"})
              </Typography>
            )}
          </Box>

          <BaseChart
            variant="bare"
            option={legsOption}
            height={340}
            loading={focusLoading}
            error={focusError ? `Failed to load legs: ${focusError}` : null}
            emptyText="No close rows in the window for this security"
          />
          <Box sx={{ display: "flex", alignItems: "center", mt: 2, mb: 0.5 }}>
            <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
              {metric.label} gauge
            </Typography>
            <InfoMark title={metric.label} description={metric.hint} />
            <Box sx={{ flex: 1 }} />
          </Box>
          <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, mb: 0.5, flexWrap: "wrap" }}>
            {GAUGE_METRICS.map((m) => (
              <Tooltip key={m.key} title={m.hint} arrow>
                <Box
                  onClick={() => setMetricKey(m.key)}
                  sx={{
                    px: 1,
                    py: 0.25,
                    borderRadius: 1,
                    cursor: "pointer",
                    fontSize: 12,
                    fontWeight: m.key === metricKey ? 700 : 400,
                    border: "1px solid",
                    borderColor:
                      m.key === metricKey ? "primary.main" : "divider",
                    color: m.key === metricKey ? "primary.main" : "text.secondary",
                  }}
                >
                  {m.label}
                </Box>
              </Tooltip>
            ))}
          </Box>
          <BaseChart
            variant="bare"
            option={gaugeOption}
            height={260}
            loading={focusLoading}
            error={focusError ? `Failed to load gauges: ${focusError}` : null}
            emptyText="No gauge rows in the window for this security"
          />

          <Box sx={{ display: "flex", alignItems: "center", mt: 2, mb: 0.5 }}>
            <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
              Legs ({legs.length})
            </Typography>
            <InfoMark
              title="Legs"
              description={
                "The window's confirmed zigzag legs — pivot frozen once " +
                "the close reversed >=5% off the running extreme. The " +
                "tail row's Confirmed = open (provisional; its pivot can " +
                "still move). Reliefs = the >=2% moves against the leg " +
                "closed by a later new extreme."
              }
            />
          </Box>
          <ExpandedTable
            columns={legColumns}
            rows={legs}
            rowKey={(r) => r.start_date}
            maxHeight={300}
          />
        </Box>
      ) : null}
    </Box>
  );
}

/** The registry hint for a metric key (the chips' + toggles' tooltip). */
function metricHint(key: string): string {
  return GAUGE_METRICS.find((m) => m.key === key)?.hint ?? "";
}
