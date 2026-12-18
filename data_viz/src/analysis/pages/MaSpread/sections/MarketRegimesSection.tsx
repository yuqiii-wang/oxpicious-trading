/**
 * MarketRegimesSection — the stats.market_regimes daily label's
 * contiguous spans (the market_regime_spans table): calm = the market's
 * quiet background stretches, hot = elevated volatility WITH volume
 * expansion, panic = elevated volatility without it, quiet = volume
 * expansion without price movement. Multi-select among ALL regimes —
 * calm included (its grey shade marks the calm stretches). Each picked
 * regime shades its spans in its palette color (calm grey / hot purple /
 * panic red / quiet blue — the same accents the forecast tables color
 * their regime cells with); the caption reports each pick's span count /
 * days / last end.
 *
 * The SECOND row (2026-12-16, user-directed — mirroring the Trend
 * section): the span filter by length rank within the code's own
 * same-regime spans (the trend filter's grammar — 100% all / 20% top /
 * 80% regular; the rank computed client-side, the spans table has none).
 * It appears only once a regime chip is picked; the buttons sit
 * DISABLED while the spans are unavailable (loading / none); clicking a
 * button auto-unticks the others (single-select, the scalar state).
 *
 * THE WAIT AUDIT (2026-12-16, user-directed "implement Market Regimes in
 * ma-spread 100%/20%/80%"): the spans' change-wait tables fitted on the
 * first 80% of the trailing-5y window and realized on the last 20%
 * (regime x maturity medians, in traded rows), the live span's own
 * reading and its per-day exit likelihoods — the
 * /market-regimes/wait-audit endpoint's payload rendered as token lines,
 * the method in the InfoMark popover.
 */
import { Box, Chip, Typography } from "@mui/material";
import {
  REGIME_ACCENT_COLORS,
  REGIME_LABELS,
  ALL_REGIMES,
} from "@/shared/charts/regimeBands";
import type {
  MarketRegime,
  MarketRegimeSpans,
  MarketRegimeWaitAudit,
} from "@shared/types";
import { InfoMark } from "@/shared/components/description";
import { TREND_SPAN_FILTERS, type TrendSpanFilter } from "../chartOption";
import { SectionLabel } from "../SectionLabel";
import { PERIOD_GRID_SX, PERIOD_CHIP_SX } from "../constants";

interface Props {
  regimePicks: Set<MarketRegime>;
  onToggle: (r: MarketRegime) => void;
  disabled: boolean;
  loading: boolean;
  regimeSpans: Partial<MarketRegimeSpans> | null;
  /** The spans' 80/20 change-wait audit (null = not fetched / none). */
  waitAudit: MarketRegimeWaitAudit | null;
  /** The 2nd row's span filter (default "all"). */
  spanFilter: TrendSpanFilter;
  onSpanFilter: (f: TrendSpanFilter) => void;
}

const AUDIT_INFO = (
  "The code's regime spans over the trailing five years (100%), split in " +
  "time: the first 80% fits the change-wait tables, the last 20% " +
  "validates them. A cell = (regime x maturity): a span day is mature " +
  "once its span has run past the regime's train mean length. Numbers " +
  "are median traded rows until the regime changes; each cell shows " +
  "young | mature, train then test. The live span (holding the newest " +
  "date) sits out of every fit and reads against its own cell. " +
  "Study: temp_scripts/regime_change_wait_train_test_study_2026-12-16.py."
);

const fmtD = (v: number | null | undefined): string =>
  v == null ? "—" : `${Math.round(v)}d`;

export function MarketRegimesSection({
  regimePicks,
  onToggle,
  disabled,
  loading,
  regimeSpans,
  waitAudit,
  spanFilter,
  onSpanFilter,
}: Props) {
  // The 2nd row's data readiness: the spans landed AND at least one
  // regime carries spans (loading or a fetched-but-empty record = not
  // available — the buttons sit disabled, user-directed).
  const spansReady =
    regimeSpans != null &&
    Object.values(regimeSpans).some((l) => (l?.length ?? 0) > 0);
  const cellOf = (r: MarketRegime, maturity: "young" | "mature") =>
    waitAudit?.cells.find((c) => c.regime === r && c.maturity === maturity) ??
    null;
  const live = waitAudit?.live ?? null;
  const liveTrans = live != null
    ? waitAudit?.transitions.find((t) => t.regime === live.regime) ?? null
    : null;
  const liveTarget = live != null
    ? waitAudit?.targets.find((t) => t.regime === live.regime) ?? null
    : null;

  return (
    <>
      <Box sx={{ ...PERIOD_GRID_SX, mt: 1 }}>
        <SectionLabel
          id="marketRegimes"
          active={regimePicks.size > 0}
          suffix={loading ? " — loading…" : ""}
        />
        {ALL_REGIMES.map((r, col) => (
          <Chip
            key={r}
            label={REGIME_LABELS[r]}
            size="small"
            clickable
            disabled={disabled}
            color={regimePicks.has(r) ? "primary" : "default"}
            variant={regimePicks.has(r) ? "filled" : "outlined"}
            onClick={() => onToggle(r)}
            sx={{
              gridColumn: col + 1,
              ...PERIOD_CHIP_SX,
              ...(regimePicks.has(r)
                ? {
                    color: REGIME_ACCENT_COLORS[r],
                    borderColor: REGIME_ACCENT_COLORS[r],
                  }
                : {}),
            }}
          />
        ))}
        {/* 2nd row — the span filter by length rank within the code's
            own same-regime spans (the Trend row's grammar): shows only
            once a regime chip is picked; the buttons sit DISABLED until
            the spans land; single-select (the scalar filter state
            auto-unticks the others). */}
        {regimePicks.size > 0 &&
          TREND_SPAN_FILTERS.map((f, col) => (
            <Chip
              key={f.key}
              label={f.label}
              size="small"
              disabled={!spansReady}
              color={spanFilter === f.key ? "primary" : "default"}
              variant={spanFilter === f.key ? "filled" : "outlined"}
              onClick={() => onSpanFilter(f.key)}
              sx={{ gridColumn: col + 1, ...PERIOD_CHIP_SX }}
            />
          ))}
      </Box>
      {regimePicks.size > 0 && (
        <Typography
          variant="caption"
          color="text.secondary"
          sx={{ display: "block", mt: 0.5, px: 0.5, fontSize: "0.65rem" }}
        >
          {regimeSpans == null
            ? "fetching the code's regime spans…"
            : ALL_REGIMES.filter((r) => regimePicks.has(r))
                .map((r) => {
                  const spans = regimeSpans[r] ?? [];
                  const days = spans.reduce((a, sp) => a + sp.spanDays, 0);
                  return `${REGIME_LABELS[r]}: ${
                    spans.length === 0
                      ? "no spans"
                      : `${spans.length} span${spans.length === 1 ? "" : "s"} · ${days}d · last ${spans[spans.length - 1].endDate}`
                  }`;
                })
                .join(" · ") + " · source: stats.market_regimes (vol_z / amt_z vs own trailing 252d, bars ±1.0σ)"}
          {spansReady && spanFilter !== "all" && (
            <>
              {" · "}
              {spanFilter === "top"
                ? "20% top — the longest spans only"
                : "80% regular — the shorter spans only"}
              {" (ranked by span length within the code's own spans of the same regime; ties ride together)"}
            </>
          )}
        </Typography>
      )}
      {waitAudit != null && (
        <Box sx={{ mt: 0.5, px: 0.5 }}>
          <Typography
            variant="caption"
            color="text.secondary"
            sx={{ display: "block", fontSize: "0.65rem" }}
          >
            <InfoMark title="Regime wait audit (80/20)" description={AUDIT_INFO} />{" "}
            wait audit · {waitAudit.train_spans} train / {waitAudit.test_spans} test
            spans{live != null && (
              <> · now <b>{REGIME_LABELS[live.regime]}</b> held {live.days}d ·
                {" "}change wait {fmtD(live.median_wait_days)} [
                {fmtD(live.p25_days)}–{fmtD(live.p75_days)}]</>
            )}
          </Typography>
          <Typography
            variant="caption"
            color="text.secondary"
            sx={{ display: "block", fontSize: "0.65rem" }}
          >
            change wait train (young | mature):{" "}
            {ALL_REGIMES.map((r) => {
              const y = cellOf(r, "young");
              const m = cellOf(r, "mature");
              return `${REGIME_LABELS[r]} ${fmtD(y?.median_days ?? null)} | ${fmtD(m?.median_days ?? null)}`;
            }).join(" · ")}
            {" "}· test:{" "}
            {ALL_REGIMES.map((r) => {
              const y = cellOf(r, "young");
              const m = cellOf(r, "mature");
              const f = (c: { test_median_days: number | null } | null) =>
                c?.test_median_days == null ? "—" : `${Math.round(c.test_median_days)}d`;
              return `${REGIME_LABELS[r]} ${f(y)} | ${f(m)}`;
            }).join(" · ")}
          </Typography>
          {live != null && liveTrans != null && (
            <Typography
              variant="caption"
              color="text.secondary"
              sx={{ display: "block", fontSize: "0.65rem" }}
            >
              exits/day from {REGIME_LABELS[live.regime]}:{" "}
              {Object.entries(liveTrans.exits)
                .map(([to, pct]) => `${REGIME_LABELS[to as MarketRegime]} ${pct.toFixed(1)}%`)
                .join(" · ") || "—"}
              {liveTarget != null && (
                <> · {liveTarget.kind === "alarm" ? "alarm (hot/panic)" : "calm"} median{" "}
                  {fmtD(liveTarget.median_days)} [{fmtD(liveTarget.p25_days)}–
                  {fmtD(liveTarget.p75_days)}]</>
              )}
            </Typography>
          )}
        </Box>
      )}
    </>
  );
}
