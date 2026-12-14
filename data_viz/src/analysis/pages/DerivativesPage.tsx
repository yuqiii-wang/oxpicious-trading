/**
 * Derivatives — list of derivatives analyses.
 *
 * Mirrors CommonsPage / CompositesPage structure. Each card navigates to a
 * detail page under /analysis/derivatives/<slug>. Add new derivatives
 * analyses to the DERIVATIVES_ANALYSES array below.
 */
import { Box, Typography } from "@mui/material";
import { useNavigate } from "react-router-dom";
import { TrendingUp } from "@mui/icons-material";
import AnalysisCard from "@/shared/components/analysis-card/AnalysisCard";

interface DerivativesAnalysis {
  /** Slug used in the URL: /analysis/derivatives/<slug>. */
  slug: string;
  /** Display title. */
  title: string;
  /** One-sentence description of what the analysis computes. */
  description: string;
  /** A few keyword tags. */
  tags: string[];
}

export const DERIVATIVES_ANALYSES: DerivativesAnalysis[] = [
  {
    slug: "margin-trends",
    title: "Margin Trends",
    description:
      "融资 margin flows over the industry and exchange scopes, with " +
      "daily returns shaded by margin-buy intensity.",
    tags: ["融资", "margin", "flows"],
  },
  {
    slug: "futures",
    title: "Futures Basis Analysis",
    description:
      "CFFEX futures vs underlying price curves with the basis gap in " +
      "the tooltip and the 20-day rolling correlation.",
    tags: ["futures", "basis", "correlation"],
  },
  {
    slug: "options",
    title: "Options Analysis",
    description:
      "Open-interest wall, volatility smile, and Greeks for SZSE ETF " +
      "and CFFEX index options.",
    tags: ["OI wall", "vol smile", "Greeks"],
  },
];

export default function DerivativesPage() {
  const navigate = useNavigate();

  return (
    <Box>
      <Typography variant="h5" sx={{ fontWeight: 700, mb: 0.5 }}>
        Derivatives
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
        Derivatives analyses — options, futures, and other derivative instruments.
      </Typography>
      {DERIVATIVES_ANALYSES.length === 0 ? (
        <Box
          sx={{
            p: 4,
            border: "1px dashed",
            borderColor: "divider",
            borderRadius: 1,
            color: "text.secondary",
            display: "flex",
            alignItems: "center",
            gap: 1,
          }}
        >
          <TrendingUp fontSize="small" />
          <Typography variant="body2">
            No derivatives analyses yet — add entries to <code>DERIVATIVES_ANALYSES</code> to populate this page.
          </Typography>
        </Box>
      ) : (
        <Box
          sx={{
            display: "grid",
            gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr", md: "1fr 1fr 1fr" },
            gap: 2,
          }}
        >
          {DERIVATIVES_ANALYSES.map((a) => (
            <AnalysisCard
              key={a.slug}
              icon={<TrendingUp fontSize="small" color="primary" />}
              title={a.title}
              description={a.description}
              tags={a.tags}
              onOpen={() => navigate(`/analysis/derivatives/${a.slug}`)}
            />
          ))}
        </Box>
      )}
    </Box>
  );
}
