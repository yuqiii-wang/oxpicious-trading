/**
 * BondYieldCurvesPanel — the merged ChinaBond yield-curve card.
 *
 * ONE parent box, two stacked plots over ONE shared time window:
 *   • Yield (%)   — the card's own chart; carries the ONLY time slider
 *   • Spread (bp) — the secondary plot in the card's footer slot, NO slider:
 *                   it follows the yield plot's window through the manual
 *                   dataZoom broadcast (chartRefs + zoomSyncing, the
 *                   time-slider-dev stacked-panel pattern). echarts.connect
 *                   alone cannot reach a slider-less sibling: a slider
 *                   dispatches its action with the slider's component id,
 *                   and the stripped chart has no component with that id.
 *
 * The family toggle selects which curve set fills both plots (the keys are
 * the stable API / label-dim vocabulary; the chip text and subtitle carry
 * the semantic names):
 *   CGB   China Government Bonds 国债                lines = tenors 1Y/5Y/10Y/30Y
 *         spread = TERM spread 期限利差 (tenor yield − 1Y CGB)
 *   MTN   Medium-Term Notes 中短期票据               lines = ratings at one tenor
 *   LGFV  LGFV bonds 城投债                           spread = CREDIT spread 信用利差
 *   T2    Bank Tier-2 capital bonds 二级资本债         (curve yield − same-tenor CGB)
 *   NCD   Negotiable CDs 同业存单
 *
 * Both plots join the page's connect group, so the crosshair and the zoom
 * window stay shared with the other debt panels (the page's established
 * mechanism). Spreads are pipeline-computed (stats.debt_treasury.term_spread_*,
 * stats.debt_credit_curve.spread_pct); the chart only converts % → bp.
 *
 * The x-axis is ALWAYS the page payload's date axis (identity dates ⊇ every
 * curve's dates), so both plots stay mounted across family toggles and the
 * live zoom window survives (EChart's viewport preservation).
 */
import { useCallback, useMemo, useRef, useState } from "react";
import type * as echarts from "echarts";
import type { LineSeriesOption, YAXisComponentOption } from "echarts";
import { Box, Stack, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import RefreshButton from "@/components/RefreshButton";
import { fetchDebtCredit } from "@/lib/api-client";
import { fmtNum, fmtPct } from "@/lib/series";
import { BaseChart, useChartData, useChartThemeMode } from "@/shared/charts/base-chart";
import { stripZoomSlider } from "@/shared/charts/dataZoom";
import { useDateTickGranularity } from "@/shared/charts/useDateTickGranularity";
import type { AiAskSpec } from "@/shared/ai-ask";
import { useDocs } from "@/shared/docs";
import type { DebtCreditRow, DebtDailyResponse } from "@shared/types";
import type { ThemeMode } from "@/store/filters";
import {
  CHINABOND_SERIES,
  TREASURY_TERM_SPREAD_SERIES,
  MUTED_INLINE_COLOR,
  axisColors,
  commonGrid,
  creditRatingColor,
} from "@/theme/chart-palette";
import { showsZoomWindow } from "@/shared/charts/useZoomBroadcast";
import { buildBaseOption, DEBT_CHART_GROUP } from "./base-option";

type BondFamily = "cgb" | "mtn" | "lgbv" | "t2" | "ncd";

interface BondFamilyMeta {
  /** Toggle chip text. */
  toggle: string;
  /** Semantic name for the subtitle and the chip tooltip. */
  name: string;
  zh: string;
  /** credit_curve labels in rating order (high → low) and their display names. */
  curves: readonly string[];
  ratings: readonly string[];
  /** Offered tenors (bond_tenor labels) and the family's default. */
  tenors: readonly string[];
  defaultTenor: string;
}

const BOND_FAMILY_ORDER: readonly BondFamily[] = ["cgb", "mtn", "lgbv", "t2", "ncd"];

const BOND_FAMILY_META: Record<BondFamily, BondFamilyMeta> = {
  cgb: {
    toggle: "CGB",
    name: "China Government Bonds",
    zh: "国债",
    curves: [],
    ratings: [],
    tenors: [],
    defaultTenor: "",
  },
  mtn: {
    toggle: "MTN",
    name: "Medium-Term Notes",
    zh: "中短期票据",
    curves: ["mtn_aaa", "mtn_aa_plus", "mtn_aa"],
    ratings: ["AAA", "AA+", "AA"],
    tenors: ["1y", "2y", "3y", "5y", "7y", "10y", "all", "short", "long"],
    defaultTenor: "long",
  },
  lgbv: {
    toggle: "LGFV",
    name: "LGFV Bonds",
    zh: "城投债 · local-government financing vehicles",
    curves: ["lgbv_aaa", "lgbv_aa_plus", "lgbv_aa_2"],
    ratings: ["AAA", "AA+", "AA(2)"],
    tenors: ["1y", "2y", "3y", "5y", "7y", "10y", "all", "short", "long"],
    defaultTenor: "long",
  },
  t2: {
    toggle: "T2",
    name: "Bank Tier-2 Capital Bonds",
    zh: "二级资本债",
    curves: ["t2_aaa_minus", "t2_aa_plus", "t2_aa"],
    ratings: ["AAA-", "AA+", "AA"],
    tenors: ["1y", "2y", "3y", "5y", "7y", "10y", "all", "short", "long"],
    defaultTenor: "long",
  },
  ncd: {
    toggle: "NCD",
    name: "Negotiable Certificates of Deposit",
    zh: "同业存单",
    curves: ["ncd_aaa", "ncd_aa_plus", "ncd_aa"],
    ratings: ["AAA", "AA+", "AA"],
    tenors: ["3m", "6m", "9m", "1y", "all", "short"],
    defaultTenor: "all",
  },
};

const CREDIT_SPREAD_TITLE = "Credit spread vs CGB (信用利差)";
const CREDIT_SPREAD_NOTE = "curve yield − same-tenor CGB · bp";
const TERM_SPREAD_TITLE = "Term spread (期限利差)";
const TERM_SPREAD_NOTE = "tenor yield − 1Y CGB — the curve's slope / term premium · bp";

interface LineSpec {
  name: string;
  color: string;
  width: number;
  dashed: boolean;
  data: Array<number | null>;
}

/** A credit fetch result tagged with the selection it answers — useChartData
 *  keeps the previous result while a toggle's refetch is in flight, and the
 *  previous family's rows must never render under the new family's labels. */
interface CreditSelection {
  family: BondFamily;
  tenor: string;
  rows: DebtCreditRow[];
}

const EMPTY_ROWS: DebtCreditRow[] = [];
const EMPTY_SELECTION: CreditSelection = { family: "cgb", tenor: "", rows: EMPTY_ROWS };

/** % → bp: the display unit of both spread plots (the stored values are %). */
function toBp(v: number | null): number | null {
  return v == null ? null : v * 100;
}

function valueAxis(
  mode: ThemeMode,
  name: string,
  formatter: (v: number) => string,
): YAXisComponentOption {
  const c = axisColors(mode);
  return {
    type: "value",
    scale: true,
    name,
    nameLocation: "middle",
    nameGap: 50,
    nameTextStyle: { color: MUTED_INLINE_COLOR, fontSize: 10 },
    axisLine: { lineStyle: { color: MUTED_INLINE_COLOR } },
    axisLabel: { color: c.textColor, fontSize: 10, formatter },
    splitLine: { lineStyle: { color: c.splitLineColor, type: "dashed", opacity: 0.5 } },
  };
}

/** Dense daily line — the stacked-panel perf contract (time-slider-dev):
 *  lttb downsampling + no per-segment hit-testing on 1.7k-point lines. */
function lineSeries(line: LineSpec): LineSeriesOption {
  return {
    type: "line",
    name: line.name,
    yAxisIndex: 0,
    data: line.data,
    smooth: false,
    symbol: "none",
    sampling: "lttb",
    triggerLineEvent: false,
    lineStyle: { color: line.color, width: line.width, type: line.dashed ? "dashed" : "solid" },
    z: 3,
  };
}

interface Props {
  /** The page payload (stats.v_debt_daily) — the CGB family's data and,
   *  for every family, the shared x-axis. */
  data: DebtDailyResponse;
  markerMap: Map<string, string[]>;
  chartWidth?: number;
  /** Bumped by the page's refresh so the credit fetch re-runs with it. */
  refreshKey: number;
  /** The page-level refresh — the card's own refresh button delegates to it. */
  onRefresh: () => void;
}

export default function BondYieldCurvesPanel({
  data,
  markerMap,
  chartWidth,
  refreshKey,
  onRefresh,
}: Props) {
  const themeMode = useChartThemeMode();
  const [family, setFamily] = useState<BondFamily>("cgb");
  const [tenor, setTenor] = useState<string>(BOND_FAMILY_META.mtn.defaultTenor);
  const meta = BOND_FAMILY_META[family];
  const isCgb = family === "cgb";
  const dates = data.dates;

  const handleFamilyChange = useCallback(
    (f: BondFamily) => {
      setFamily(f);
      if (!BOND_FAMILY_META[f].tenors.includes(tenor)) {
        setTenor(BOND_FAMILY_META[f].defaultTenor);
      }
    },
    [tenor],
  );

  const { data: creditSel, loading: creditLoading, error: creditError } =
    useChartData<CreditSelection>(
      () =>
        isCgb
          ? Promise.resolve(EMPTY_SELECTION)
          : fetchDebtCredit(family, tenor).then((d) => ({ family, tenor, rows: d.rows })),
      [family, tenor, refreshKey],
    );
  const creditRows =
    !isCgb && creditSel && creditSel.family === family && creditSel.tenor === tenor
      ? creditSel.rows
      : EMPTY_ROWS;
  const loading = !isCgb && creditLoading;
  const error = !isCgb && creditError
    ? `Failed to load ${meta.name} ${meta.zh} curves: ${creditError}`
    : null;

  const byKey = useMemo(() => {
    const m = new Map<string, DebtCreditRow>();
    for (const r of creditRows) m.set(`${r.date}|${r.curve}`, r);
    return m;
  }, [creditRows]);

  const yieldLines = useMemo<LineSpec[]>(() => {
    if (isCgb) {
      return CHINABOND_SERIES.map((s) => ({
        name: s.label,
        color: s.color,
        width: 1.3,
        dashed: false,
        data: data.rows.map((r) => r[s.col]),
      }));
    }
    // Rating ramp: AAA darkest, the lightest leg dashed for light-mode contrast.
    return meta.curves.map((curve, i) => ({
      name: meta.ratings[i] ?? curve,
      color: creditRatingColor(family, i),
      width: i === 0 ? 1.8 : 1.3,
      dashed: i === meta.curves.length - 1 && i > 0,
      data: dates.map((d) => byKey.get(`${d}|${curve}`)?.yield_pct ?? null),
    }));
  }, [isCgb, family, meta, data.rows, dates, byKey]);

  const spreadLines = useMemo<LineSpec[]>(() => {
    if (isCgb) {
      return TREASURY_TERM_SPREAD_SERIES.map((s) => ({
        name: s.label,
        color: s.color,
        width: 1.3,
        dashed: false,
        data: data.rows.map((r) => toBp(r[s.col])),
      }));
    }
    return meta.curves.map((curve, i) => ({
      name: meta.ratings[i] ?? curve,
      color: creditRatingColor(family, i),
      width: i === 0 ? 1.8 : 1.3,
      dashed: i === meta.curves.length - 1 && i > 0,
      data: dates.map((d) => toBp(byKey.get(`${d}|${curve}`)?.spread_pct)),
    }));
  }, [isCgb, family, meta, data.rows, dates, byKey]);

  // Both plots share the date axis and the width → ONE zoom-aware tick
  // granularity (re-densifies year → quarter → month as the window narrows).
  const ticks = useDateTickGranularity(dates, chartWidth);

  const yieldOption = useMemo(
    () =>
      dates.length === 0
        ? null
        : buildBaseOption(
            dates,
            themeMode,
            ticks.granularity,
            {
              yAxis: [valueAxis(themeMode, "Yield (%)", fmtPct), { type: "value", scale: true, show: false }],
              series: yieldLines.map(lineSeries),
            },
            markerMap,
          ),
    [dates, themeMode, ticks.granularity, yieldLines, markerMap],
  );

  const spreadOption = useMemo(
    () =>
      dates.length === 0
        ? null
        : stripZoomSlider(
            buildBaseOption(
              dates,
              themeMode,
              ticks.granularity,
              {
                // No slider under this plot → a tighter bottom margin.
                grid: commonGrid({ left: 64, right: 64, top: 28, bottom: 34 }),
                yAxis: [valueAxis(themeMode, "Spread (bp)", fmtNum), { type: "value", scale: true, show: false }],
                series: spreadLines.map(lineSeries),
              },
              markerMap,
            ),
          ),
    [dates, themeMode, ticks.granularity, spreadLines, markerMap],
  );

  // ---- Shared window: the yield plot's slider drives the slider-less spread plot.
  // A dataZoom event on either plot re-dispatches {start, end} to the other
  // (escapeConnect: the window already reached the page group from its
  // source); the zoomSyncing flag stops the echo loop, and a sibling already
  // showing the window gets no re-send (a connect-forwarded window echoed
  // back to its source recurses — showsZoomWindow). windowRef re-applies
  // the live window when the spread plot mounts (it has no slider state of
  // its own to restore).
  const chartRefs = useRef<Array<echarts.ECharts | null>>([null, null]);
  const zoomSyncing = useRef(false);
  const windowRef = useRef<{ start: number; end: number } | null>(null);
  const handleDataZoom = useCallback(
    (idx: number) => (params: unknown) => {
      if (zoomSyncing.current) return;
      const p = params as {
        start?: number;
        end?: number;
        batch?: Array<{ start?: number; end?: number }>;
      };
      const dz = p.batch?.[0] ?? p;
      if (dz.start == null || dz.end == null) return;
      windowRef.current = { start: dz.start, end: dz.end };
      zoomSyncing.current = true;
      try {
        chartRefs.current.forEach((inst, j) => {
          if (
            j !== idx &&
            inst != null &&
            !inst.isDisposed() &&
            !showsZoomWindow(inst, dz.start, dz.end)
          ) {
            inst.dispatchAction({
              type: "dataZoom",
              start: dz.start,
              end: dz.end,
              escapeConnect: true,
            });
          }
        });
      } finally {
        zoomSyncing.current = false;
      }
    },
    [],
  );
  const chartOnReady = useCallback(
    (idx: number) => (inst: echarts.ECharts) => {
      chartRefs.current[idx] = inst;
      const win = windowRef.current;
      if (idx === 1 && win) {
        inst.dispatchAction({ type: "dataZoom", start: win.start, end: win.end, escapeConnect: true });
      }
    },
    [],
  );
  const yieldEvents = useMemo(
    () => ({
      dataZoom: (params: unknown) => {
        ticks.onEvents.datazoom?.(params);
        handleDataZoom(0)(params);
      },
    }),
    [ticks.onEvents, handleDataZoom],
  );
  const spreadEvents = useMemo(
    () => ({
      dataZoom: (params: unknown) => {
        ticks.onEvents.datazoom?.(params);
        handleDataZoom(1)(params);
      },
    }),
    [ticks.onEvents, handleDataZoom],
  );

  const docs = useDocs();
  const docId = isCgb ? "ui.debt.cgb" : `ui.debt.credit-${family}`;
  const aiAskSpec = useMemo<AiAskSpec>(
    () => ({
      intro: docs.text(docId),
      instruments: isCgb ? [{ code: "CGB", name: "China Treasury Bond yields" }] : undefined,
      series: docs.series(docId),
      notes: docs.notes(docId),
    }),
    [docs, docId, isCgb],
  );

  const subtitle = isCgb
    ? `${meta.name} ${meta.zh} · 1Y · 5Y · 10Y · 30Y — top: yield · bottom: term spread vs 1Y (bp)`
    : `${meta.name} ${meta.zh} · ${tenor.toUpperCase()} · ${meta.ratings.join(" / ")} — top: yield · bottom: credit spread vs CGB (bp)`;
  const toggleSx = { px: 1, py: 0.25, fontSize: "0.7rem" } as const;

  return (
    <BaseChart
      title="ChinaBond Yield Curves (中债收益率曲线)"
      subtitle={subtitle}
      headerAction={
        <RefreshButton
          onClick={onRefresh}
          loading={loading}
          size="tiny"
          tooltip="Refresh bond yield curves (bypass cache)"
        />
      }
      aiAsk={aiAskSpec}
      height={300}
      option={yieldOption}
      loading={loading}
      error={error}
      emptyText="No bond yield-curve rows"
      group={DEBT_CHART_GROUP}
      onReady={chartOnReady(0)}
      onEvents={yieldEvents}
      footer={
        <Box sx={{ mt: 0.75 }}>
          <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, flexWrap: "wrap", mb: 0.25 }}>
            <Typography variant="caption" sx={{ fontWeight: 700, fontSize: "0.8rem" }}>
              {isCgb ? TERM_SPREAD_TITLE : CREDIT_SPREAD_TITLE}
            </Typography>
            <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.75rem" }}>
              {isCgb ? TERM_SPREAD_NOTE : CREDIT_SPREAD_NOTE}
            </Typography>
          </Box>
          <BaseChart
            variant="bare"
            height={230}
            option={spreadOption}
            loading={loading}
            group={DEBT_CHART_GROUP}
            onReady={chartOnReady(1)}
            onEvents={spreadEvents}
          />
        </Box>
      }
    >
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap sx={{ mb: 0.5 }}>
        <ToggleButtonGroup
          size="small"
          exclusive
          value={family}
          onChange={(_, v: BondFamily | null) => v && handleFamilyChange(v)}
          title="Bond family: risk-free treasuries, then the credit curves (what retail 理财 mostly holds)"
        >
          {BOND_FAMILY_ORDER.map((f) => (
            <ToggleButton
              key={f}
              value={f}
              title={`${BOND_FAMILY_META[f].name} ${BOND_FAMILY_META[f].zh}`}
              sx={toggleSx}
            >
              {BOND_FAMILY_META[f].toggle}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
        {!isCgb && (
          <ToggleButtonGroup
            size="small"
            exclusive
            value={tenor}
            onChange={(_, v: string | null) => v && setTenor(v)}
            title="Standard tenor (标准期限)"
          >
            {meta.tenors.map((t) => (
              <ToggleButton key={t} value={t} sx={toggleSx}>
                {t.toUpperCase()}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        )}
      </Stack>
    </BaseChart>
  );
}
