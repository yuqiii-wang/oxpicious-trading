/**
 * Commons — list of shared analyses.
 *
 * Each card navigates to the analysis's detail page. New analyses can be
 * added to the COMMONS_ANALYSES array below.
 *
 * The Macro transmission card moved to the Composites tab
 * (/analysis/composites/macro) — 2026-12-06.
 */
import { Box, Typography } from "@mui/material";
import { useNavigate } from "react-router-dom";
import { ShowChart } from "@mui/icons-material";
import AnalysisCard from "@/shared/components/analysis-card/AnalysisCard";

interface CommonsAnalysis {
  /** Slug used in the URL: /analysis/commons/<slug>. */
  slug: string;
  /** Display title. */
  title: string;
  /** One-sentence description of what the analysis computes. */
  description: string;
  /** A few keyword tags. */
  tags: string[];
}

export const COMMONS_ANALYSES: CommonsAnalysis[] = [
  {
    slug: "ma-spread",
    title: "MA-Spread",
    description:
      "A security's 9-pair moving-average grid — short vs long curves " +
      "with growth/decline fill and per-period stats.",
    tags: ["MA pairs", "trend", "stats"],
  },
  {
    slug: "market-beta",
    title: "Market Beta",
    description:
      "Each industry's member indices rebased to 100 over the visible " +
      "window, with the mean line and ±1σ band per pool size.",
    tags: ["industry", "rebase", "dispersion"],
  },
  {
    slug: "pe",
    title: "PE",
    description:
      "Per-security close vs PE and trailing-12m dividend yield, with " +
      "the band-break valuation streaks.",
    tags: ["PE", "dividend yield", "valuation"],
  },
  {
    slug: "dividends",
    title: "Dividends",
    description:
      "Ex-dividend dates marked on the price chart (ETF/Stock) or the " +
      "OHLC + PE baseline (Index).",
    tags: ["dividends", "events", "price chart"],
  },
  {
    slug: "etf-holdings",
    title: "Securities Holdings",
    description:
      "Composition by industry, or who holds the security — 前十大股东 " +
      "and ETF top holders per periodic report.",
    tags: ["holders", "composition", "reports"],
  },
  {
    slug: "entity",
    title: "Entity",
    description:
      "The holder registry seen from the holder — entities by type and " +
      "each one's positions across the stocks and ETFs it holds.",
    tags: ["entity", "positions", "stakes"],
  },
  {
    slug: "market-crowdedness",
    title: "Market Crowdedness",
    description:
      "How concentrated a pool's trading is in its hottest stocks (top " +
      "10% by trading amount), scored by level plus flow change.",
    tags: ["crowdedness", "concentration", "hot stocks"],
  },
  {
    slug: "volatility",
    title: "Volatility",
    description:
      "Realized-volatility panel — close-to-close HV, EWMA, the 20-day " +
      "estimator comparison, percentile/z-score gauges and the " +
      "overnight/intraday split.",
    tags: ["HV", "EWMA", "estimators", "regime"],
  },
  {
    slug: "holiday",
    title: "Holiday",
    description:
      "How the market trades around weekends and holidays — median " +
      "return, win rate and turnover gap by session offset before and " +
      "after each closure.",
    tags: ["holiday", "weekend", "session offsets"],
  },
];

export default function CommonsPage() {
  const navigate = useNavigate();

  return (
    <Box>
      <Typography variant="h5" sx={{ fontWeight: 700, mb: 0.5 }}>
        Commons
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
        Shared analyses — pick one to drill in.
      </Typography>
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr", md: "1fr 1fr 1fr" },
          gap: 2,
        }}
      >
        {COMMONS_ANALYSES.map((a) => (
          <AnalysisCard
            key={a.slug}
            icon={<ShowChart fontSize="small" color="primary" />}
            title={a.title}
            description={a.description}
            tags={a.tags}
            onOpen={() => navigate(`/analysis/commons/${a.slug}`)}
          />
        ))}
      </Box>
    </Box>
  );
}
