/**
 * Composites — list of composite analyses.
 *
 * Mirrors CommonsPage structure. Each card navigates to a detail page under
 * /analysis/composites/<slug>. Add new composite analyses to the
 * COMPOSITE_ANALYSES array below.
 *
 * The AI / news-corpus items that used to live here moved to the Text tab
 * (TextPage.tsx, /analysis/text/<slug>) — 2026-11-29. The Macro
 * transmission card moved here from the Commons tab — 2026-12-06. The
 * Signal Rules Audit moved to the Signals tab
 * (/analysis/signals/signal-rules-audit) — 2026-12-13.
 */
import { Box, Typography } from "@mui/material";
import { useNavigate } from "react-router-dom";
import { Layers } from "@mui/icons-material";
import AnalysisCard from "@/shared/components/analysis-card/AnalysisCard";

interface CompositeAnalysis {
  /** Slug used in the URL: /analysis/composites/<slug>. */
  slug: string;
  /** Display title. */
  title: string;
  /** One-sentence description of what the analysis computes. */
  description: string;
  /** A few keyword tags. */
  tags: string[];
}

export const COMPOSITE_ANALYSES: CompositeAnalysis[] = [
  {
    slug: "macro",
    title: "Macro — US / global → CN transmission (外盘传导)",
    description:
      "How much of the overnight S&P 500 move each CN index prices at " +
      "open/close, beside the US→CN rates, gold and OMO policy-rate " +
      "pass-throughs.",
    tags: ["S&P 500", "pass-through", "OMO"],
  },
  {
    slug: "opposite-industry-correlations",
    title: "Opposite Industry Correlations",
    description:
      "Industry MA trends with the broad-market benchmark removed, " +
      "auditing raw vs removed correlation and the opposite score over " +
      "20/60/252-day windows.",
    tags: ["industry", "benchmark-removed", "opposite score"],
  },
  {
    slug: "rise-fall-asymmetry",
    title: "Rise/Fall Asymmetry (涨跌不对称)",
    description:
      "How fast a security rises vs falls — zigzag legs with per-leg " +
      "speed/duration/relief metrics, daily speed/duration/gap " +
      "asymmetry gauges with own-history percentiles, and the " +
      "cross-code snapshot.",
    tags: ["zigzag legs", "speed ratio", "rebound", "gap asymmetry"],
  },
];

export default function CompositesPage() {
  const navigate = useNavigate();

  return (
    <Box>
      <Typography variant="h5" sx={{ fontWeight: 700, mb: 0.5 }}>
        Composites
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
        Composite analyses — multi-factor blends and combined views.
      </Typography>
      {COMPOSITE_ANALYSES.length === 0 ? (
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
          <Layers fontSize="small" />
          <Typography variant="body2">
            No composite analyses yet — add entries to <code>COMPOSITE_ANALYSES</code> to populate this page.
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
          {COMPOSITE_ANALYSES.map((a) => (
            <AnalysisCard
              key={a.slug}
              icon={<Layers fontSize="small" color="primary" />}
              title={a.title}
              description={a.description}
              tags={a.tags}
              onOpen={() => navigate(`/analysis/composites/${a.slug}`)}
            />
          ))}
        </Box>
      )}
    </Box>
  );
}
