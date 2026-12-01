/**
 * Text — list of the news/text-corpus analyses.
 *
 * Mirrors CompositesPage structure. Each card navigates to a detail page
 * under /analysis/text/<slug>. Add new text analyses to the TEXT_ANALYSES
 * array below.
 */
import { Box, Card, CardActionArea, CardContent, Typography } from "@mui/material";
import { useNavigate } from "react-router-dom";
import { Notes } from "@mui/icons-material";

interface TextAnalysis {
  /** Slug used in the URL: /analysis/text/<slug>. */
  slug: string;
  /** Display title. */
  title: string;
  /** Short description of what the analysis computes. */
  description: string;
}

export const TEXT_ANALYSES: TextAnalysis[] = [
  {
    slug: "ai-market-qa",
    title: "AI Market Sentiments QA (AI 市场情绪问答)",
    description:
      "The LLM Q&A knowledge base feed (llm.llm_qa): one ask-and-answer " +
      "per industry per day, scoped by the classification pick or the " +
      "top-ranked HYPE/DRAIN industries, over the benchmark price chart. " +
      "The ask is the keyword audit over the Q&A corpus — per-day " +
      "occurrences of the market-description keyword families (下跌/上涨, " +
      "放量/缩量, 利空/利好) with 10y rarity ranks, read against the news " +
      "audit for tone divergence.",
  },
  {
    slug: "market-sentiment-news",
    title: "Market Sentiments News (市场情绪新闻)",
    description:
      "The raw news corpus feed (text.news: zhihu recaps, gov policy, " +
      "PBoC ops) under the same scope, day pick, and keyword search. The " +
      "ask is the keyword audit — per-day occurrence counts of the " +
      "market-description keyword families (下跌/上涨, 放量/缩量, 利空/利好) " +
      "with 10y rarity ranks.",
  },
  {
    slug: "news-audit",
    title: "News Audit (新闻审计)",
    description:
      "The 5-day provider/content audits of the news corpus: per window " +
      "per origin (provider or author) — items, digested share, average " +
      "sentiment, fake-news pct, blocked flag; per window per industry — " +
      "the same metrics plus the keyword hit rollup (distinct keywords, " +
      "mentions, articles hit).",
  },
  {
    slug: "news-text-states",
    title: "News Text States (新闻文本状态)",
    description:
      "The validated daily news-text state panel (text.news_text_daily, " +
      "built by text.news_text_daily): the CFSD-lexicon-blended " +
      "sentiment level with the shock (ewm halflife-3) and persistent " +
      "(halflife-10) state lines, the abnormal-news-flow risk flag " +
      "(63d median/IQR), sign-split article counts, and the kw_market " +
      "tone cross-check — per market scope and per-industry event days. " +
      "Fifth panel (the 2026-11-22 merge of the former Text Sentiment " +
      "Metrics page): the raw LLM-only mood layer (text." +
      "text_metrics_daily) — Tetlock abnormal-sentiment z + ma5, the " +
      "abnormal flow z, and the lexicon tone overlay. Validated on this " +
      "corpus: levels are state not direction; the persistent line is " +
      "contrarian at the monthly tail (+0.33% vs +2.14% after bottom-20% " +
      "mood months); abnormal coverage precedes lower forward returns.",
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
            <Card key={a.slug} variant="outlined" sx={{ height: "100%" }}>
              <CardActionArea
                onClick={() => navigate(`/analysis/text/${a.slug}`)}
                sx={{ height: "100%" }}
              >
                <CardContent sx={{ height: "100%", display: "flex", flexDirection: "column", gap: 1 }}>
                  <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                    <Notes fontSize="small" color="primary" />
                    <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
                      {a.title}
                    </Typography>
                  </Box>
                  <Typography variant="body2" color="text.secondary" sx={{ flexGrow: 1 }}>
                    {a.description}
                  </Typography>
                </CardContent>
              </CardActionArea>
            </Card>
          ))}
        </Box>
      )}
    </Box>
  );
}
