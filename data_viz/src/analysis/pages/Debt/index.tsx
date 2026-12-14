/**
 * Debt — the Analysis app's Debt tab landing page (/analysis/debt): one
 * card per derived analysis (the analysis.debt_* tables built by
 * analysis.debt_analytics); each card navigates to its dedicated page
 * (/analysis/debt/<slug>). Same shape as the Commons / Derivatives /
 * Composites landing pages.
 */
import { Box, Typography } from "@mui/material";
import { useNavigate } from "react-router-dom";
import { ShowChart } from "@mui/icons-material";
import AnalysisCard from "@/shared/components/analysis-card/AnalysisCard";
import { DEBT_ANALYSES } from "./constants";

export default function DebtPage() {
  const navigate = useNavigate();
  return (
    <Box>
      <Typography variant="h5" sx={{ fontWeight: 700, mb: 0.5 }}>
        Debt (债券分析)
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
        Rates &amp; relative value off the ChinaBond curve and the PBoC
        policy rates — pick one to drill in (analysis.debt_analytics).
      </Typography>
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr", md: "1fr 1fr 1fr" },
          gap: 2,
        }}
      >
        {DEBT_ANALYSES.map((a) => (
          <AnalysisCard
            key={a.slug}
            icon={<ShowChart fontSize="small" color="primary" />}
            title={a.title}
            description={a.description}
            tags={a.tags}
            onOpen={() => navigate(`/analysis/debt/${a.slug}`)}
          />
        ))}
      </Box>
    </Box>
  );
}
