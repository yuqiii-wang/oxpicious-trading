/**
 * Text — list of the news/text-corpus analyses.
 *
 * Mirrors CompositesPage structure. Each card navigates to a detail page
 * under /analysis/text/<slug>. Add new text analyses to the TEXT_ANALYSES
 * array below.
 */
import { Box, Typography } from "@mui/material";
import { useNavigate } from "react-router-dom";
import { Notes } from "@mui/icons-material";
import AnalysisCard from "@/shared/components/analysis-card/AnalysisCard";

interface TextAnalysis {
  /** Slug used in the URL: /analysis/text/<slug>. */
  slug: string;
  /** Display title. */
  title: string;
  /** One-sentence description of what the analysis computes. */
  description: string;
  /** A few keyword tags. */
  tags: string[];
}

export const TEXT_ANALYSES: TextAnalysis[] = [
  {
    slug: "ai-market-qa",
    title: "AI Market Sentiments QA (AI 市场情绪问答)",
    description:
      "One LLM ask-and-answer per industry per day over the benchmark " +
      "price chart, with the keyword audit across the Q&A corpus.",
    tags: ["LLM Q&A", "keyword audit", "industry"],
  },
  {
    slug: "market-sentiment-news",
    title: "Market Sentiments News (市场情绪新闻)",
    description:
      "The raw news corpus feed under the same scope and keyword search, " +
      "with per-day keyword-family counts and 10y rarity ranks.",
    tags: ["news", "keyword audit", "rarity"],
  },
  {
    slug: "news-text-states",
    title: "News Text States (新闻文本状态)",
    description:
      "The daily news-mood panel — mean LLM sentiment per source class " +
      "read against the index and its own quantiles, a same-day reading " +
      "never a forecast.",
    tags: ["sentiment", "mood", "source class"],
  },
  {
    slug: "trending-topics",
    title: "Trending Topics (热门话题)",
    description:
      "Per topic, how many digested articles mention its keywords " +
      "against a 60-day baseline, each set beside its underlying's " +
      "same-day move.",
    tags: ["topics", "burst", "keywords"],
  },
];

export default function TextPage() {
  const navigate = useNavigate();

  return (
    <Box>
      <Typography variant="h5" sx={{ fontWeight: 700, mb: 0.5 }}>
        Text
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
        Text analyses — the news / LLM-text corpus feeds, audits, and daily state panels.
      </Typography>
      {TEXT_ANALYSES.length === 0 ? (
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
          <Notes fontSize="small" />
          <Typography variant="body2">
            No text analyses yet — add entries to <code>TEXT_ANALYSES</code> to populate this page.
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
          {TEXT_ANALYSES.map((a) => (
            <AnalysisCard
              key={a.slug}
              icon={<Notes fontSize="small" color="primary" />}
              title={a.title}
              description={a.description}
              tags={a.tags}
              onOpen={() => navigate(`/analysis/text/${a.slug}`)}
            />
          ))}
        </Box>
      )}
    </Box>
  );
}
