/**
 * EntityCompositionBars — per-BUCKET STACKED bar chart of ONE holder
 * entity's positions across the securities it holds (the Entity page's main
 * view). The display logic mirrors the ETF Holdings page's
 * QuarterlyCompositionBars, whose segments are industries; here a segment is
 * a SECURITY (stock or ETF). The BARS toggle picks the granularity
 * (user-directed 2026-12-07 "do quarterly aggregation over holdings"):
 * one bar per calendar QUARTER of the report dates (the default), or one
 * bar per REPORT DATE bare — report dates are staggered across sources, so
 * the bare view is noisy (49 bars for a wide entity, most sparse).
 *
 * MEASURE — a position's ABSOLUTE size, never the holding ratio
 * (user-directed 2026-12-06; the ratio is a share of each security's own
 * capital, no float list prints one, and 35 counted full-list rows lack
 * it). The Quantity | Value control picks it:
 *   • quantity — the holding count the report prints (股 / 份); covers
 *     every counted position.
 *   • value — quantity × the security's close at the report date (CNY): one
 *     scale across securities, comparable across a split / bonus issue. A
 *     position with no close at its report date is UNPRICED — it is left
 *     out of the Value bars and said so (the tooltip counts them per bar,
 *     the note under the chart per entity); most ETFs' price history only
 *     starts 2026-07-31.
 * The bars are NOT normalized to 100%: their heights compare across bars.
 * A position exists only where a security's top-N list names the holder, so
 * every bar is of the DISCLOSED positions.
 *
 * Data: GET /api/sec-holders/entity?holder_id=…&sec_type=… — one position
 * per (security, report date); the page's Stock | ETF scope (always set —
 * the two types are never aggregated) narrows them to one security type.
 *
 * Rendering:
 *   • One series (one color) per security, colored via a WEIGHT-ORDERED
 *     BLUE RAMP (expiryBlueColor: darkest blue = the largest measure across
 *     the bars — the entity's largest disclosed positions, NOT the latest
 *     bar's, which is often a sparse one). An entity can hold hundreds of
 *     securities: the top N by that order are listed (the Top control),
 *     every other security is folded into one grey "Others" segment.
 *   • A quarter bar folds every report date inside it — a security's
 *     freshest report in the quarter wins (never a sum of snapshots of one
 *     position); the bare-date view keeps them apart. Nothing is carried
 *     forward to fill a bucket — the caption under the chart says so, and
 *     the tooltip counts the positions in each bar.
 *   • Every bar carries a TICK indicator: clicking a bar EXPANDS it — a ✓
 *     badge is drawn above ticked bars, unticked bars dim while any bar is
 *     ticked, and the table below shows the ticked bars in the active
 *     measure (the other measure muted under each number)
 *     (user-directed 2026-12-07 "on single bar click to expand this quarter
 *     holdings"):
 *       - exactly 1 ticked bar → that bar's positions, the largest first;
 *       - 2 or more ticked bars → a comparison: each security's measure on
 *         every ticked bar, the consecutive changes and the total change
 *         (NEW / EXIT when a security enters / leaves the entity's lists).
 *   • A position the report names on its FLOAT list only is flagged. Most
 *     are a plain fact — the stored full list does not rank the holder, so
 *     no stake is printed and the count is its unrestricted shares; where
 *     the report reached the table with NO full list the date is a data gap
 *     (a fully restricted holder is absent, nothing vouches for the count),
 *     said in the tooltip, the table's date headers and a note here
 *     (HOLDER_LIST_TYPE_FLOAT / isFloatNoFull).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Alert, Box, Chip, Stack, Typography } from "@mui/material";
import { BarChart as BarChartIcon } from "@mui/icons-material";
import ChartCard from "@/shared/components/ChartCard";
import RefreshButton from "@/components/RefreshButton";
import NavToggleGroup from "@/shared/components/sec-classification/NavToggleGroup";
import type { NavToggleOption } from "@/shared/components/sec-classification/NavToggleGroup";
import EntityPositionsTable from "./EntityPositionsTable";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import {
  HttpError,
  fetchHolderEntity,
  invalidateHolderEntityCache,
  type HolderEntityScope,
} from "@/lib/api-client";
import { NEUTRAL_FILL, expiryBlueColor } from "@/theme/chart-palette";
import type { HolderEntityResponse } from "@shared/types";
import {
  bucketTotal,
  buildEntityBars,
  orderSecurities,
  type EntityBucket,
  type EntityGranularity,
  type EntityMeasure,
} from "./entityModel";
import { buildEntityBarsOption, TICK_BADGE_SERIES } from "./entityBarsOption";

/** How many securities get a series of their own (the rest fold into
 *  "Others"); "all" = every security. */
type TopKey = "10" | "20" | "50" | "all";
const TOP_OPTIONS: ReadonlyArray<NavToggleOption<TopKey>> = [
  { value: "10", label: "Top 10" },
  { value: "20", label: "Top 20" },
  { value: "50", label: "Top 50" },
  { value: "all", label: "All" },
];

/** What a position is measured by (see the module doc). Quantity first —
 *  it is the number the report prints; value needs a close at the date. */
const MEASURE_OPTIONS: ReadonlyArray<NavToggleOption<EntityMeasure>> = [
  { value: "quantity", label: "Quantity" },
  { value: "value", label: "Value (× price)" },
];

/** What one bar holds (user-directed 2026-12-07 "do quarterly aggregation
 *  over holdings"): the calendar quarter of the report dates, or each
 *  report date bare. Quarterly first — it is the readable default. */
const GRANULARITY_OPTIONS: ReadonlyArray<NavToggleOption<EntityGranularity>> = [
  { value: "quarter", label: "Quarterly" },
  { value: "date", label: "Report date" },
];

/** The fold's color — the palette's neutral grey. */
const OTHERS_COLOR = NEUTRAL_FILL;

// identity-stable empties, so the derived memos do not churn on a null model
const NO_BUCKETS: EntityBucket[] = [];
const NO_CODES: string[] = [];

/** What the positions are in, per scope: [singular, plural]. The page is
 *  always scoped to ONE security type — stocks and ETFs are never
 *  aggregated into one view (user-directed 2026-12-07). */
const SCOPE_NOUNS: Record<HolderEntityScope, [string, string]> = {
  stock: ["stock", "stocks"],
  etf: ["ETF", "ETFs"],
};

interface Props {
  /** The holder entity's id (its name as the registry keys it). */
  holderId: string;
  /** The page's security-type scope — its Stock | ETF filter, always set
   *  (the two security types are never aggregated). */
  scope?: HolderEntityScope;
}

export default function EntityCompositionBars({ holderId, scope }: Props) {
  const themeMode = useChartThemeMode();
  const [data, setData] = useState<HolderEntityResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The scope names a security type the entity holds none of (HTTP 404)
  const [scopeEmpty, setScopeEmpty] = useState(false);
  // Indexes (into the dates) of the TICKED bars, ascending — a multi-select
  // that drives the table below the chart.
  const [tickedIdxs, setTickedIdxs] = useState<number[]>([]);
  const [topKey, setTopKey] = useState<TopKey>(TOP_OPTIONS[0].value);
  const topN = topKey === "all" ? 0 : Number(topKey);
  const [measure, setMeasure] = useState<EntityMeasure>(MEASURE_OPTIONS[0].value);
  const [granularity, setGranularity] = useState<EntityGranularity>("quarter");
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    if (!holderId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setScopeEmpty(false);
    setTickedIdxs([]);
    setData(null);
    fetchHolderEntity(holderId, scope)
      .then((d) => {
        if (cancelled) return;
        setData(d);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        // not an error: the entity simply holds nothing of the scoped type
        if (e instanceof HttpError && e.status === 404) setScopeEmpty(true);
        else setError(e.message);
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [holderId, scope, refreshKey]);

  const handleRefresh = () => {
    invalidateHolderEntityCache(holderId);
    setRefreshKey((k) => k + 1);
  };

  const bars = useMemo(
    () => (data ? buildEntityBars(data.positions, granularity) : null),
    [data, granularity],
  );
  const buckets = bars?.bars ?? NO_BUCKETS;

  // -------------------------------------------------------------------------
  // Deterministic security → color map: the top N securities in series
  // order on the blue ramp, the fold in grey. The order follows the ACTIVE
  // measure (largest across the dates), so the darkest blue is always one
  // of the entity's largest disclosed positions.
  // -------------------------------------------------------------------------
  const ordered = useMemo(
    () => (bars ? orderSecurities(bars, measure) : NO_CODES),
    [bars, measure],
  );
  const listed = useMemo(
    () => (topN > 0 ? ordered.slice(0, topN) : ordered),
    [ordered, topN],
  );
  const others = useMemo(() => ordered.slice(listed.length), [ordered, listed]);
  const colorByCode = useMemo<Record<string, string>>(() => {
    const map: Record<string, string> = {};
    listed.forEach((code, i) => {
      map[code] = expiryBlueColor(i, listed.length);
    });
    return map;
  }, [listed]);
  const labelByCode = useMemo<Record<string, string>>(() => {
    const map: Record<string, string> = {};
    for (const code of ordered) {
      map[code] = bars?.securities.get(code)?.label ?? code;
    }
    return map;
  }, [bars, ordered]);

  // -------------------------------------------------------------------------
  // Bar chart option — stacked by the measure, one series per listed
  // security + the fold + a custom ✓-badge overlay marking the ticked bars.
  // -------------------------------------------------------------------------
  const anyTicked = tickedIdxs.length > 0;

  // Whether any bucket has a position the measure can show at all (Value has
  // nothing to draw when no position is priced).
  const plottable = useMemo(
    () => buckets.some((b) => bucketTotal(b, measure) != null),
    [buckets, measure],
  );

  const option = useMemo(
    () => (bars && plottable
      ? buildEntityBarsOption({
          mode: themeMode,
          bars,
          measure,
          granularity,
          listed,
          others,
          labelByCode,
          colorByCode,
          othersColor: OTHERS_COLOR,
          tickedIdxs,
        })
      : null),
    [bars, plottable, themeMode, measure, granularity, listed, others, labelByCode, colorByCode, tickedIdxs],
  );

  // Bar click → toggle that bar's TICK (any segment of the stacked bar
  // works — every series shares the same dataIndex). 1 tick EXPANDS that
  // bar (its positions table below); 2+ compare (user-directed 2026-12-07
  // "on single bar click to expand this quarter holdings").
  const handleBarClick = useCallback(
    (params: unknown) => {
      const p = params as {
        componentType?: string;
        seriesName?: string;
        dataIndex?: number;
      };
      if (p.componentType !== "series" || typeof p.dataIndex !== "number") return;
      if (p.seriesName === TICK_BADGE_SERIES) return;
      if (p.dataIndex < 0 || p.dataIndex >= buckets.length) return;
      setTickedIdxs((cur) =>
        cur.includes(p.dataIndex)
          ? cur.filter((i) => i !== p.dataIndex)
          : [...cur, p.dataIndex].sort((a, b) => a - b),
      );
    },
    [buckets.length],
  );

  // a granularity flip re-keys every bar — the tick indexes mean nothing there
  const handleGranularityChange = (next: EntityGranularity) => {
    setGranularity(next);
    setTickedIdxs([]);
  };

  const nSecurities = data?.n_securities ?? 0;
  const [scopeNoun, scopeNounPlural] = SCOPE_NOUNS[scope ?? "stock"];
  const perNoun = granularity === "quarter" ? "per quarter" : "per report date";
  const subtitle = buckets.length
    ? `${buckets.length} ${granularity === "quarter" ? "quarters" : "report dates"} · ${buckets[0].key} → ${buckets[buckets.length - 1].key} · ${nSecurities} ${nSecurities === 1 ? scopeNoun : scopeNounPlural} · stacked ${measure} ${perNoun} · tick bars: 1 = positions, 2+ = compare`
    : "No positions";

  // (The cause is data-state, not law — today most ETFs' price history
  // starts 2026-07-31 — so the empty text states only what it knows.)
  const emptyText = scopeEmpty
    ? `${holderId} is on no ${scopeNoun} top-N holder list — nothing to show for this filter.`
    : measure === "value" && !plottable
      ? `None of ${holderId}'s positions can be priced — no held security has a close at its report date. Switch to Quantity.`
      : `No positions for ${holderId} in stats.sec_holder_positions.`;

  // The note under the chart: what the active measure leaves out, and why.
  const nPositions = data?.positions.length ?? 0;
  const unpricedNote = measure === "value" && bars && bars.nUnpriced > 0
    ? `${bars.nUnpriced} of ${nPositions} positions are unpriced — no close at their report date (ETFs ${bars.nUnpricedByType.etf}, stocks ${bars.nUnpricedByType.stock}) — and are left out of the Value bars. Quantity covers them.`
    : null;
  const noCountNote = measure === "quantity" && bars && bars.nNoCount > 0
    ? `${bars.nNoCount} of ${nPositions} positions are listed without a count and are left out of the bars.`
    : null;
  // Float-list positions — the report names the holder on its float list
  // only. A report stored with NO full list is a data gap (warning); the
  // plain case is one sentence folded into the description note under the
  // chart (not its own box). Per bar: the tooltip and the table's headers.
  const nPlain = bars ? bars.nFloat - bars.nNoFull : 0;
  const noFullBucketNoun = granularity === "quarter" ? "quarter" : "report date";
  const noFullNote = bars && bars.nNoFull > 0
    ? `${bars.nNoFull} of ${nPositions} positions in ${bars.nNoFullBuckets} ${noFullBucketNoun}${bars.nNoFullBuckets === 1 ? "" : "s"} come from reports stored with their float list only (the full top-10 list is missing from the data): no stake is printed, holders whose shares are all restricted are absent, and nothing vouches for the count.`
    : null;
  const floatNote = nPlain > 0
    ? `${nPlain} of ${nPositions} positions are float-list only — not ranked on the report's full top-10 list; the count is the unrestricted shares and no stake is printed.`
    : null;

  return (
    <ChartCard
      title={`${holderId} — Positions by Security`}
      subtitle={`${subtitle} · absolute (not normalized)`}
      action={
        <RefreshButton
          onClick={handleRefresh}
          loading={loading}
          size="tiny"
          tooltip={`Refresh the positions of ${holderId}`}
        />
      }
    >
      <BaseChart
        variant="bare"
        option={option}
        loading={loading}
        error={error ? `Failed to load the entity's positions: ${error}` : null}
        emptyText={emptyText}
        height={360}
        onEvents={{ click: handleBarClick }}
      >
        <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 0.5 }} flexWrap="wrap" useFlexGap>
          <Chip
            icon={<BarChartIcon />}
            label={`absolute stacked · ${measure === "value" ? "quantity × close at the report date" : "shares / units held"}`}
            size="small"
            variant="outlined"
            sx={{ fontSize: "0.65rem", height: 20 }}
          />
          {data?.holder_type_label && (
            <Chip
              label={[data.holder_type_label, data.holder_sub_type_label]
                .filter(Boolean)
                .join(" · ")}
              size="small"
              variant="outlined"
              sx={{ fontSize: "0.65rem", height: 20 }}
            />
          )}
          {anyTicked && (
            <Chip
              label={`${tickedIdxs.length} ticked · ${
                tickedIdxs.length === 1 ? "positions" : "changes table"
              }`}
              size="small"
              color="primary"
              variant="outlined"
              onDelete={() => setTickedIdxs([])}
              sx={{ fontSize: "0.65rem", height: 20 }}
            />
          )}
          <Box sx={{ flexGrow: 1 }} />
          <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem" }}>
            measure
          </Typography>
          <NavToggleGroup<EntityMeasure>
            value={measure}
            options={MEASURE_OPTIONS}
            onChange={setMeasure}
            ariaLabel="what a position is measured by"
          />
          <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem", ml: 0.75 }}>
            bars
          </Typography>
          <NavToggleGroup<EntityGranularity>
            value={granularity}
            options={GRANULARITY_OPTIONS}
            onChange={handleGranularityChange}
            ariaLabel="what one bar holds"
          />
          <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem", ml: 0.75 }}>
            series
          </Typography>
          <NavToggleGroup<TopKey>
            value={topKey}
            options={TOP_OPTIONS}
            onChange={setTopKey}
            ariaLabel="securities listed as their own series"
          />
        </Stack>
      </BaseChart>
      {/* Read-before-comparing note: the bars differ in coverage by
        disclosure calendar, not only by holding. The float-list-only count
        folds in here as part of this description — not a box of its own
        (user-directed 2026-12-07). */}
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ display: "block", mt: 0.5, fontSize: "0.68rem", lineHeight: 1.4 }}
      >
        {granularity === "quarter"
          ? "Each bar holds the positions whose reports fall in that quarter — a security's freshest report in it wins. Bars differ in how many reports land in them (sources are staggered: ETFs at half-year ends, stocks at quarter ends)."
          : "Each bar holds the positions whose report is dated that day. Sources disclose on different calendars, so bars differ in how many positions they carry — compare Σ where the position counts match."}
        {floatNote ? ` ${floatNote}` : ""}
      </Typography>
      {unpricedNote && (
        <Alert severity="warning" icon={false} sx={{ mt: 0.5, py: 0.5, fontSize: "0.72rem" }}>
          {unpricedNote}
        </Alert>
      )}
      {noCountNote && (
        <Alert severity="info" icon={false} sx={{ mt: 0.5, py: 0.5, fontSize: "0.72rem" }}>
          {noCountNote}
        </Alert>
      )}
      {noFullNote && (
        <Alert severity="warning" icon={false} sx={{ mt: 0.5, py: 0.5, fontSize: "0.72rem" }}>
          {noFullNote}
        </Alert>
      )}
      {tickedIdxs.length >= 1 && (
        <Box sx={{ mt: 2 }}>
          <Typography
            variant="caption"
            sx={{ fontSize: "0.75rem", fontWeight: 600, display: "block", mb: 0.5 }}
            color="text.secondary"
          >
            {tickedIdxs.length === 1
              ? `${granularity === "quarter" ? "Positions in" : "Positions on"} ${buckets[tickedIdxs[0]]?.key} — the entity's holding in every security its lists name there`
              : `Position changes · ${tickedIdxs
                .map((i) => buckets[i]?.key)
                .filter(Boolean)
                .join(" → ")} — the entity's ${measure} in each security, per ticked bar`}
          </Typography>
          <EntityPositionsTable
            bars={bars}
            buckets={buckets}
            tickedIdxs={tickedIdxs}
            colorByCode={colorByCode}
            measure={measure}
          />
        </Box>
      )}
    </ChartCard>
  );
}
