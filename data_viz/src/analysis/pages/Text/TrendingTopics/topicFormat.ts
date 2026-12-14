/**
 * Trending Topics — pure derivations and formatting (no React): the
 * label-code constants the page reads (the static.label_dim mirror — the
 * API validates the same sets), the talk-direction lean, the
 * price-confirmed reading, and the number formats of the table / charts.
 */
import type {
  NewsTopicBasis,
  NewsTrendingRow,
} from "@shared/types";
import type { NewsTopicRef } from "@/lib/api-client/text-news-topics";

/** 'news_topic_kind' codes (text.news_topic_presence.topic_kind). */
export const TOPIC_KIND = {
  industry: 0,
  market_state: 1,
  theme: 2,
} as const;

/** 'news_trend_level' codes (text.news_topic_presence.trend_level). */
export const TREND_LEVEL = {
  none: 0,
  elevated: 1,
  burst: 2,
  strong: 3,
} as const;

export const KIND_LABEL: Record<number, string> = {
  [TOPIC_KIND.industry]: "Industry",
  [TOPIC_KIND.market_state]: "Market state",
  [TOPIC_KIND.theme]: "Theme",
};

export const LEVEL_LABEL: Record<number, string> = {
  [TREND_LEVEL.none]: "None",
  [TREND_LEVEL.elevated]: "Elevated",
  [TREND_LEVEL.burst]: "Burst",
  [TREND_LEVEL.strong]: "Strong",
};

/** A same-day underlying move of at least this size "confirms" the
 *  increment (the API's BIG_MOVE — the evidence ladder's step). */
export const BIG_MOVE = 0.02;

/** The talk-direction lean needs this many articles separating the sharp
 *  up words from the down words (the 2026-12-13 measurement: on burst
 *  days a margin under this reads no better than a coin). */
export const TALK_MARGIN = 2;

export type TalkLean = "up" | "down" | "mixed" | null;

/** Which way the topic's articles lean: "up" / "down" when the sharp
 *  direction words differ by at least TALK_MARGIN articles, "mixed"
 *  below that, null when the topic carries no direction reading (the
 *  market-state / theme topics). */
export function talkLean(
  nUp: number | null,
  nDn: number | null,
): TalkLean {
  if (nUp == null || nDn == null) return null;
  const diff = nUp - nDn;
  if (diff >= TALK_MARGIN) return "up";
  if (diff <= -TALK_MARGIN) return "down";
  return "mixed";
}

/** TRUE when the underlying's same-day move reached BIG_MOVE (the
 *  increment came with a significant price change); null without a move. */
export function isPriceConfirmed(ret: number | null): boolean | null {
  return ret == null ? null : Math.abs(ret) >= BIG_MOVE;
}

/** "—" for a missing value, else a signed percent ("+1.23%"). */
export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return `${v > 0 ? "+" : ""}${(v * 100).toFixed(digits)}%`;
}

/** "—" for a missing value, else the plain number. */
export function fmtNum(
  v: number | null | undefined,
  digits = 1,
): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return v.toFixed(digits);
}

/** "12 vs 3.4 (×3.5)" — the day's articles against the topic's baseline.
 *  A thin baseline keeps its decimals ("2 vs 0.02 · ×118"): a "vs 0.0"
 *  hides what the multiple is measured against. */
export function fmtVersusBaseline(
  n: number,
  base: number | null,
): string {
  if (base == null || base <= 0) return String(n);
  const baseDigits = base >= 10 ? 0 : base >= 1 ? 1 : 2;
  const multiple = n / base;
  const multDigits = multiple >= 10 ? 0 : 1;
  return `${n} vs ${base.toFixed(baseDigits)} (×${multiple.toFixed(multDigits)})`;
}

/** The evidence-ladder bucket labels — width_bucket(z, [1, 1.5, 2, 3]):
 *  0 = z < 1, 1 = 1..1.5, 2 = 1.5..2, 3 = 2..3, 4 = z >= 3 (the panel's
 *  own elevated / burst / strong cuts). */
export function ladderBinLabel(bin: number): string {
  switch (bin) {
    case 0: return "z < 1";
    case 1: return "1 – 1.5";
    case 2: return "1.5 – 2";
    case 3: return "2 – 3";
    default: return "z ≥ 3";
  }
}

/** What a topic's underlying move is read from, for the page's captions. */
export function basisLabel(basis: NewsTopicBasis | null): string {
  switch (basis) {
    case "composite": return "industry composite";
    case "mapped_index": return "mean of the industry's mapped indices";
    case "mapped_etf": return "mean of the industry's mapped ETFs";
    case "market": return "SSE Composite";
    default: return "no priced underlying";
  }
}

/** A row's topic address — what the series / keywords / underlyings
 *  readers take. */
export function refOf(row: {
  topic_kind: number;
  industry_id: string | null;
  category_code: number | null;
}): NewsTopicRef {
  return {
    topic_kind: row.topic_kind,
    industry_id: row.industry_id,
    category_code: row.category_code,
  };
}

/** The stable React key / Map key of a topic address. */
export function refKey(ref: NewsTopicRef | null): string {
  if (ref == null) return "";
  const id = ref.industry_id ?? ref.category_code ?? "";
  return `${ref.topic_kind}|${id}`;
}

/** A topic's flattened identity — the panel's own key (the presence
 *  table's unique-index identity, COALESCE(industry_id, category_code)):
 *  an industry topic's industry_id, else its category code as text. The
 *  trending calendar's topic scope rides these. */
export function topicKeyOf(ref: NewsTopicRef): string {
  return ref.industry_id ?? String(ref.category_code ?? "");
}

/** Stable empty ref list for memo dependencies. */
export const NO_KINDS: number[] = [];

/** The topic's kind as the kinds filter of the trending list. */
export function kindsOf(kind: number): number[] {
  return [kind];
}

/** A trending row's topic name with its kind when it is not an industry. */
export function topicCaption(row: NewsTrendingRow): string {
  return row.topic_kind === TOPIC_KIND.industry
    ? row.label
    : `${row.label} · ${KIND_LABEL[row.topic_kind] ?? ""}`;
}
