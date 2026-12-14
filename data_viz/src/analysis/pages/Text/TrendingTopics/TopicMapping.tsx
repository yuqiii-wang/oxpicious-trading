/**
 * TopicMapping — the explicit mapping block under a trending topic row:
 * WHICH keywords feed the topic (the static.keyword_maps vocabulary, with
 * the day's counts), and WHICH securities the topic's industry maps to
 * (stats.sec_classification — its indices and ETFs with the day's return).
 *
 * Page-local composition of shared parts (ui-reuse rung 4): the keyword
 * grid is the shared ExpandedTable; the securities are MUI chips. The
 * reads are the panel's keywords / underlyings endpoints (the api
 * client's LRU cache serves a re-expansion instantly).
 */
import { useMemo, useState } from "react";
import {
  Box,
  Chip,
  CircularProgress,
  Typography,
} from "@mui/material";
import { useChartData } from "@/shared/charts/base-chart";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import {
  fetchNewsTopicKeywords,
  fetchNewsTopicUnderlyings,
} from "@/lib/api-client/text-news-topics";
import type {
  NewsTopicBasis,
  NewsTopicKeywordMapsTo,
  NewsTopicKeywordRow,
  NewsTopicUnderlying,
  NewsTopicUnderlyingsResponse,
} from "@shared/types";
import {
  KIND_LABEL,
  TOPIC_KIND,
  basisLabel,
  fmtNum,
  fmtPct,
  refKey,
  refOf,
} from "./topicFormat";
import type { NewsTrendingRow } from "@shared/types";

/** The keyword grid's row: the API row plus the OTHER topics the word
 *  also maps to (this topic filtered out). */
interface KeywordGridRow extends NewsTopicKeywordRow {
  others: NewsTopicKeywordMapsTo[];
}

const NONE_KEYWORDS: KeywordGridRow[] = [];

const keywordColumns: ExpandedTableColumn<KeywordGridRow>[] = [
  {
    key: "keyword",
    label: "Keyword",
    width: 150,
    render: (r) => (
      <Typography component="span" variant="body2" sx={{ fontFamily: "monospace" }}>
        {r.keyword}
      </Typography>
    ),
  },
  {
    key: "n_articles",
    label: "Articles",
    align: "right",
    width: 90,
    info: "Articles of the viewed day that mention the word inside this topic (— when the word did not fire that day).",
    render: (r) => (
      <Typography component="span" variant="body2" sx={{ fontWeight: 600 }}>
        {r.n_articles == null ? "—" : r.n_articles}
      </Typography>
    ),
  },
  {
    key: "base_articles",
    label: "Baseline",
    align: "right",
    width: 90,
    info: "The word's expected article count — the mean over the trailing 60 trading days.",
    render: (r) => fmtNum(r.base_articles, 2),
  },
  {
    key: "z",
    label: "z",
    align: "right",
    width: 70,
    info: "The word's own presence increment against its trailing baseline (sqrt-count z).",
    render: (r) => fmtNum(r.z, 2),
  },
  {
    key: "n_mentions",
    label: "Mentions",
    align: "right",
    width: 90,
    info: "Total occurrences of the word across that day's articles.",
    render: (r) => fmtNum(r.n_mentions, 0),
  },
  {
    key: "others",
    label: "Also maps to",
    info: "Other topics the same keyword feeds — its mentions count for each of them.",
    render: (r) =>
      r.others.length === 0 ? (
        <Typography component="span" variant="caption" color="text.disabled">
          only this topic
        </Typography>
      ) : (
        <Box component="span" sx={{ display: "flex", flexWrap: "wrap", gap: 0.5 }}>
          {r.others.map((m) => (
            <Chip
              key={refKey(m)}
              size="small"
              variant="outlined"
              label={`${m.label} · ${KIND_LABEL[m.topic_kind] ?? ""}`}
            />
          ))}
        </Box>
      ),
  },
];

/** How many mapped securities the block lists before its "show all". */
const SECURITIES_SHOWN = 12;

function securityChipColor(s: NewsTopicUnderlying): "success" | "error" | "default" {
  if (s.ret == null) return "default";
  return s.ret > 0 ? "success" : "error";
}

interface Props {
  /** The trending row being expanded. */
  row: NewsTrendingRow;
  /** The viewed trading day (null = the ledger's latest). */
  date: string | null;
  /** The topic's underlying basis (read off its series response). */
  basis: NewsTopicBasis | null;
}

export default function TopicMapping({ row, date, basis }: Props) {
  const ref = refOf(row);
  const key = refKey(ref);
  const keywords = useChartData(
    () => fetchNewsTopicKeywords(ref, date),
    [key, date],
  );
  const underlyings = useChartData<NewsTopicUnderlyingsResponse | null>(
    () => (row.industry_id == null
      ? Promise.resolve(null)
      : fetchNewsTopicUnderlyings(row.industry_id, date)),
    [key, date],
  );

  const keywordRows = useMemo<KeywordGridRow[]>(() => {
    const rows = keywords.data?.rows;
    if (!rows) return NONE_KEYWORDS;
    return rows.map((r) => ({
      ...r,
      others: r.maps_to.filter((m) => refKey(m) !== key),
    }));
  }, [keywords.data, key]);

  const [showAll, setShowAll] = useState(false);
  const securities = underlyings.data?.rows ?? [];
  const shown = showAll ? securities : securities.slice(0, SECURITIES_SHOWN);
  const industry = row.industry_id;
  // the chips list only the mapped securities PRICED on the viewed day (a
  // mapped index without a bar that day is counted, not listed)
  const count = (n: number | null, one: string, many: string) =>
    `${n ?? "—"} ${n === 1 ? one : many}`;

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5, py: 1 }}>
      <Typography variant="caption" color="text.secondary">
        {keywords.data?.rows.length ?? "…"} keywords → <b>{row.label}</b>
        {row.sector_label ? ` (${row.sector_label})` : ""} → underlying:{" "}
        {basisLabel(basis)}
      </Typography>

      <Box>
        <Typography variant="caption" sx={{ fontWeight: 700 }}>
          Keywords of the topic (the day&apos;s counts)
        </Typography>
        {keywords.loading && <CircularProgress size={12} sx={{ ml: 1 }} />}
        {keywords.error && (
          <Typography variant="caption" color="error" sx={{ ml: 1 }}>
            failed: {keywords.error}
          </Typography>
        )}
        <ExpandedTable<KeywordGridRow>
          columns={keywordColumns}
          rows={keywordRows}
          rowKey={(r) => r.keyword}
          maxHeight={240}
          zebra={false}
          emptyState={
            <Typography variant="caption" color="text.secondary" sx={{ p: 1 }}>
              No keywords loaded
            </Typography>
          }
        />
      </Box>

      {industry != null && (
        <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
          <Typography variant="caption" sx={{ fontWeight: 700 }}>
            Mapped securities · {underlyings.data?.label ?? industry}
            {underlyings.data?.sector_label ? ` (${underlyings.data.sector_label})` : ""}
            {underlyings.data?.n_indices == null ? "" : ` · ${count(underlyings.data.n_indices, "index", "indices")}, ${count(underlyings.data.n_etfs, "ETF", "ETFs")}, ${count(underlyings.data.n_stocks, "stock", "stocks")} mapped`}
            {securities.length > 0 ? ` · ${securities.length} priced on the day` : ""}
          </Typography>
          {underlyings.loading && <CircularProgress size={12} />}
          {underlyings.error && (
            <Typography variant="caption" color="error">
              failed: {underlyings.error}
            </Typography>
          )}
          {underlyings.data != null && securities.length === 0 && (
            <Typography variant="caption" color="text.secondary">
              No priced index or ETF maps to this industry — no underlying move to read.
            </Typography>
          )}
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.5 }}>
            {shown.map((s) => (
              <Chip
                key={s.code}
                size="small"
                variant="outlined"
                color={securityChipColor(s)}
                label={`${s.type === "index" ? "idx" : "ETF"} ${s.name} ${fmtPct(s.ret)}`}
                title={`${s.type} ${s.code}${s.aum != null ? ` · aum ${s.aum.toFixed(0)}` : ""}`}
              />
            ))}
            {!showAll && securities.length > SECURITIES_SHOWN && (
              <Chip
                size="small"
                label={`+${securities.length - SECURITIES_SHOWN} more`}
                onClick={() => setShowAll(true)}
              />
            )}
          </Box>
        </Box>
      )}

      {row.topic_kind !== TOPIC_KIND.industry && (
        <Typography variant="caption" color="text.secondary">
          A {KIND_LABEL[row.topic_kind]?.toLowerCase()} topic has no security mapping — its
          underlying is the market index.
        </Typography>
      )}
    </Box>
  );
}
