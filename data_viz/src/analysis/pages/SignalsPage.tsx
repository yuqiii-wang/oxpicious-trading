/**
 * Signals — list of trading-signal analyses.
 *
 * Each card navigates to the signal's detail page. New signals can be
 * added to the SIGNALS_ANALYSES array below.
 */
import { Box, Typography } from "@mui/material";
import { useNavigate } from "react-router-dom";
import { ShowChart } from "@mui/icons-material";
import AnalysisCard from "@/shared/components/analysis-card/AnalysisCard";

interface SignalItem {
  /** Slug used in the URL: /analysis/signals/<slug>. */
  slug: string;
  /** Display title. */
  title: string;
  /** One-sentence description of what the signal computes. */
  description: string;
  /** A few keyword tags. */
  tags: string[];
}

export const SIGNALS_ANALYSES: SignalItem[] = [
  {
    slug: "recent-movements",
    title: "Short-Term Movs",
    description:
      "Per-security short-term price-movement signals over the daily " +
      "OHLC + MA trend chart.",
    tags: ["signals", "OHLC", "short-term"],
  },
  {
    slug: "hedge-pairs",
    title: "Hedge Pairs",
    description:
      "Two industries (subject vs benchmark, role-swappable) with the " +
      "pair portfolio's close curves, hedge-ratio trend and replayed " +
      "signal history.",
    tags: ["pairs", "hedge ratio", "history"],
  },
  {
    slug: "oracle",
    title: "Oracle",
    description:
      "The hindsight oracle — a perfect-foresight action at every " +
      "5-bar-window local extreme, buy at minima / sell at maxima.",
    tags: ["hindsight", "pivots", "benchmark"],
  },
  {
    slug: "valuation",
    title: "Valuation",
    description:
      "The picked security's valuation rules above the chart with a " +
      "curve per rule, and the forecast performance history below.",
    tags: ["PE", "spread", "performance"],
  },
  {
    slug: "risks",
    title: "Risks",
    description:
      "Risk gauges over the industry and exchange margin scopes — a " +
      "risk curve per rule with percentile side zones and the month-end " +
      "forecast history.",
    tags: ["margin", "risk curves", "forecast"],
  },
  {
    slug: "custom",
    title: "Custom",
    description:
      "Lightweight custom rules fired as defined — the Short-Term Movs " +
      "cell grammar above the chart, the fired events below.",
    tags: ["custom rules", "cell grammar", "events"],
  },
  {
    slug: "trend-regimes",
    title: "Trends & Regimes",
    description:
      "The day signal meta — the trend / regime day context and the " +
      "MA-chain alignment as rules above the chart, a day-state lane per " +
      "rule, the same-state runs below (imported, never recomputed).",
    tags: ["day context", "trend regime", "MA alignment"],
  },
  {
    slug: "signal-rules-audit",
    title: "Signal Rules Audit (信号规则审计)",
    description:
      "Per year per family signal counts and per ordered pair the " +
      "co-firing overlap judged by lift, Jaccard and conflict splits.",
    tags: ["audit", "co-firing", "lift"],
  },
];

export default function SignalsPage() {
  const navigate = useNavigate();

  return (
    <Box>
      <Typography variant="h5" sx={{ fontWeight: 700, mb: 0.5 }}>
        Signals
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
        Trading-signal analyses — pick one to drill in.
      </Typography>
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr", md: "1fr 1fr 1fr" },
          gap: 2,
        }}
      >
        {SIGNALS_ANALYSES.map((a) => (
          <AnalysisCard
            key={a.slug}
            icon={<ShowChart fontSize="small" color="primary" />}
            title={a.title}
            description={a.description}
            tags={a.tags}
            onOpen={() => navigate(`/analysis/signals/${a.slug}`)}
          />
        ))}
      </Box>
    </Box>
  );
}
