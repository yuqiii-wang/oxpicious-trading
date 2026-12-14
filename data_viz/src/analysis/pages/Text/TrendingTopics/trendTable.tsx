/**
 * trendTable — the trending list's columns (the table under the panel):
 * one row per topic that reached the picked rung on the viewed trading
 * day. Each cell sets the panel reading beside its meaning — the rung,
 * the articles against the topic's baseline, the presence increment, the
 * talk direction, and the underlying's same-day move. Pure cell renderers
 * + the column list; the page owns the rows and the row click.
 */
import type { ReactNode } from "react";
import { Box, Chip, Typography } from "@mui/material";
import { DOWN_COLOR, UP_COLOR } from "@/theme/chart-palette";
import type { ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import type { NewsTrendingRow } from "@shared/types";
import {
  BIG_MOVE,
  KIND_LABEL,
  LEVEL_LABEL,
  TOPIC_KIND,
  TREND_LEVEL,
  fmtNum,
  fmtPct,
  isPriceConfirmed,
  talkLean,
} from "./topicFormat";

/** A trending row beside its registry's link figures (the burst-day
 *  move against the other days' — the size of the topic's link). */
export interface TopicRow extends NewsTrendingRow {
  burst_move: number | null;
  other_move: number | null;
  n_bursts: number | null;
}

/** A bold main line over a muted caption — the table's two-line cell. */
function twoLine(main: ReactNode, caption?: ReactNode): ReactNode {
  return (
    <Box component="span" sx={{ display: "flex", flexDirection: "column", lineHeight: 1.3 }}>
      <Typography component="span" variant="body2">{main}</Typography>
      {caption != null && (
        <Typography component="span" variant="caption" color="text.secondary">
          {caption}
        </Typography>
      )}
    </Box>
  );
}

function topicCell(r: TopicRow): ReactNode {
  return twoLine(
    <Typography component="span" variant="body2" sx={{ fontWeight: 600 }}>
      {r.label}
    </Typography>,
    r.topic_kind === TOPIC_KIND.industry
      ? (r.sector_label ?? "outside the security classification")
      : `${KIND_LABEL[r.topic_kind] ?? ""} topic`,
  );
}

function levelCell(r: TopicRow): ReactNode {
  if (r.trend_level === TREND_LEVEL.none) {
    return <Typography component="span" variant="body2" color="text.disabled">—</Typography>;
  }
  const color = r.trend_level === TREND_LEVEL.elevated ? "warning" : "error";
  const variant = r.trend_level === TREND_LEVEL.strong ? "filled" : "outlined";
  return (
    <Chip
      size="small"
      color={color}
      variant={variant}
      label={`${LEVEL_LABEL[r.trend_level] ?? ""}${r.streak_days >= 2 ? ` ×${r.streak_days}` : ""}`}
    />
  );
}

function articlesCell(r: TopicRow): ReactNode {
  const base = r.base_articles;
  return twoLine(
    <Typography component="span" variant="body2" sx={{ fontWeight: 600 }}>
      {r.n_articles}
    </Typography>,
    base == null || base <= 0
      ? undefined
      : `vs ${base.toFixed(base >= 10 ? 0 : base >= 1 ? 1 : 2)} · ×${(r.n_articles / base).toFixed(r.n_articles / base >= 10 ? 0 : 1)}`,
  );
}

function incrementCell(r: TopicRow): ReactNode {
  return twoLine(
    fmtNum(r.z, 2),
    `share z ${fmtNum(r.share_z, 2)}`,
  );
}

function talkCell(r: TopicRow): ReactNode {
  if (r.n_up_articles == null || r.n_dn_articles == null) {
    return (
      <Typography component="span" variant="caption" color="text.disabled">
        no direction words
      </Typography>
    );
  }
  const lean = talkLean(r.n_up_articles, r.n_dn_articles);
  return twoLine(
    <Box component="span" sx={{ display: "inline-flex", gap: 1 }}>
      <Typography component="span" variant="body2" sx={{ color: UP_COLOR }}>
        ↑ {r.n_up_articles}
      </Typography>
      <Typography component="span" variant="body2" sx={{ color: DOWN_COLOR }}>
        ↓ {r.n_dn_articles}
      </Typography>
    </Box>,
    lean === "up" ? "leans up"
      : lean === "down" ? "leans down"
        : "mixed",
  );
}

function moveCell(r: TopicRow): ReactNode {
  if (r.ret == null) {
    return (
      <Typography component="span" variant="caption" color="text.disabled">
        {r.underlying_basis == null ? "no priced underlying" : "—"}
      </Typography>
    );
  }
  const confirmed = isPriceConfirmed(r.ret);
  return twoLine(
    <Typography
      component="span"
      variant="body2"
      sx={{ fontWeight: 600, color: r.ret > 0 ? UP_COLOR : r.ret < 0 ? DOWN_COLOR : undefined }}
    >
      {fmtPct(r.ret)}
    </Typography>,
    confirmed
      ? (
        <Chip
          size="small"
          color="info"
          variant="outlined"
          label={`move ≥ ${Math.round(BIG_MOVE * 100)}%`}
          sx={{ height: 18, fontSize: "0.65rem" }}
        />
      )
      : `under ${Math.round(BIG_MOVE * 100)}%`,
  );
}

function linkCell(r: TopicRow): ReactNode {
  if (r.link_corr == null) {
    return (
      <Typography component="span" variant="caption" color="text.disabled">
        {r.underlying_basis == null ? "no priced underlying" : "under 60 paired days"}
      </Typography>
    );
  }
  return twoLine(
    `ρ ${fmtNum(r.link_corr, 2)} (n ${r.link_n ?? "—"})`,
    r.burst_move != null && r.other_move != null
      ? `burst |move| ${fmtNum(r.burst_move, 2)}% vs ${fmtNum(r.other_move, 2)}%`
      : "no burst day in the window",
  );
}

export const tableColumns: ExpandedTableColumn<TopicRow>[] = [
  {
    key: "topic",
    label: "Topic",
    width: 200,
    render: topicCell,
  },
  {
    key: "trend_level",
    label: "Trend",
    width: 120,
    info:
      "The presence increment's rung against the topic's trailing 60-trading-day baseline:\n" +
      "Elevated — z ≥ 1.5 on at least 2 articles\n" +
      "Burst — z ≥ 2 on at least 3\n" +
      "Strong — z ≥ 3 on at least 5\n" +
      "×N — the rung has held N consecutive trading days.",
    render: levelCell,
  },
  {
    key: "n_articles",
    label: "Articles",
    align: "right",
    width: 130,
    info:
      "Articles of the day that mention any of the topic's keywords, over the topic's expected count (the mean of the trailing 60 trading days, the day excluded) and the multiple.",
    render: articlesCell,
  },
  {
    key: "z",
    label: "z",
    align: "right",
    width: 96,
    info:
      "THE PRESENCE INCREMENT: how far the day's article count sits above the topic's baseline, in sqrt-count standard deviations.\n" +
      "share z — the same reading on the topic's share of the day's articles (the corpus-wide attention, not just its volume).",
    render: incrementCell,
  },
  {
    key: "share",
    label: "Share",
    align: "right",
    width: 90,
    info: "The topic's articles as a share of the day's articles, and how many of its keywords fired.",
    render: (r) =>
      twoLine(
        r.share == null ? "—" : `${(r.share * 100).toFixed(0)}%`,
        `${r.n_keywords} word${r.n_keywords === 1 ? "" : "s"}`,
      ),
  },
  {
    key: "talk",
    label: "Talk ↑ / ↓",
    width: 130,
    info:
      "Articles of the day that also carry a sharp UP price word (sharp up / gap up / break up) and a sharp DOWN one.\n" +
      "The lean needs a margin of 2 articles; industry topics only — a market-state or theme topic has no direction words.",
    render: talkCell,
  },
  {
    key: "ret",
    label: "Underlying · same day",
    align: "right",
    width: 160,
    info:
      "The topic's underlying return on the SAME day the articles appeared: the industry composite (its mapped indices / ETFs where no composite exists), the SSE Composite for market-state and theme topics.\n" +
      "The increment tracks the SIZE of this move — a same-day reading, not a forecast.",
    render: moveCell,
  },
  {
    key: "ret_next",
    label: "Next day",
    align: "right",
    width: 90,
    info:
      "The underlying's NEXT-day return — shown for completeness: the increment shows no relation to it.",
    render: (r) => (
      <Typography component="span" variant="body2" color="text.secondary">
        {fmtPct(r.ret_next)}
      </Typography>
    ),
  },
  {
    key: "link",
    label: "Link · 1y",
    align: "right",
    width: 190,
    info:
      "The topic's measured link over the trailing year: the correlation of the increment with the underlying's absolute move, and the mean absolute move on its burst days against the other days.\n" +
      "Null under 60 paired days.",
    render: linkCell,
  },
];
