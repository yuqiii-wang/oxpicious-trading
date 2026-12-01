/**
 * IndustryCurveChart — ONE industry's composite curve.
 *
 * The light counterpart of CodeTrendChart's industry mode (one line per
 * member index, plus the benchmark series): a single line — the industry's
 * composite close (stats.industry_basic_stats 'all' slice: the member
 * indices' mean close rebased to 100 at history start) — fetched on its own
 * endpoint, so a page that only needs the industry's own curve (the News
 * page's trend card, context for the news dots) loads one series instead
 * of every member's.
 *
 * Built on the base-chart kit; the option is the pure industryCurveOption.
 */
import { useMemo } from "react";
import {
  BaseChart,
  useChartData,
  useChartThemeMode,
} from "@/shared/charts/base-chart";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import { fetchIndustryCurve } from "@/lib/api-client";
import type { IndustryCurveRow } from "@shared/types";
import { buildIndustryCurveOption } from "./industryCurveOption";

/** Identity-stable empty rows — keeps the option memo quiet until the
 *  first fetch settles (a fresh [] per render would recompute it always). */
const NO_ROWS: IndustryCurveRow[] = [];

interface Props extends BaseChartProps {
  /** The industry to plot — a catalog industry_id or a strategy theme id. */
  industryId: string;
}

export default function IndustryCurveChart({ industryId, ...base }: Props) {
  const themeMode = useChartThemeMode();
  const { data, loading, error } = useChartData(
    () => fetchIndustryCurve(industryId),
    [industryId],
  );

  const rows = data?.rows ?? NO_ROWS;
  const option = useMemo(
    () => (rows.length > 0 ? buildIndustryCurveOption(rows, themeMode) : null),
    [rows, themeMode],
  );

  const label = data?.industry_label || industryId;
  const first = rows[0]?.date;
  const last = rows.length > 0 ? rows[rows.length - 1].date : undefined;
  const span = first && last ? ` · ${first} → ${last}` : "";

  return (
    <BaseChart
      title={label}
      subtitle={
        data
          ? `Industry composite · ${rows.length.toLocaleString()} trading days${span}`
          : label
      }
      // No AI Ask — the industry curve never had one (the ask's question
      // payload is per-instrument).
      aiAsk={null}
      option={option}
      loading={loading}
      error={error ? `Failed to load industry curve: ${error}` : null}
      emptyText={`No industry composite curve for ${label}.`}
      height={280}
      {...base}
    />
  );
}
