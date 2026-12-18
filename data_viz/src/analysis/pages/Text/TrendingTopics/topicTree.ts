/**
 * topicTree — the page's TWO-COLUMN classification tree: EVERY topic is an
 * L2 chip (the Topic picker merged into the L2 rows, 2026-12-13 —
 * user-directed "merge topic to industry"); 2026-12-15 the columns are the
 * news classification's own split again (user-directed: the news scope's
 * sector and strategy had been merged into one Sector column — split them).
 *
 * The skeleton is the news corpus's own classification (the AI Market
 * Sentiments QA page's News scope), now fed as its TWO columns — the LEFT
 * source (sector → industry, industry-primary rows) and the RIGHT source
 * (strategy → theme, strategy-primary rows). The nodes no keyword topic
 * maps onto drop out, and page-owned groups complete the topic universe:
 *
 *   LEFT  (Sector → Industry)
 *     1. the industry classification's groups, in the tree's own order —
 *        金融, 科技, …;
 *     2. 未分类 — the keyword industries with no classification row (PORT,
 *        POWER_EQUIP, STRAT_MICRO): the same "outside the security
 *        classification" bucket the registry reports for them;
 *   RIGHT (Strategy → Theme)
 *     3. the strategy classification's groups — 宽基, 策略, 红利-class …;
 *     4. Market state and Theme — the kw_market word families and the
 *        kw_theme macro themes (no classification membership at all; they
 *        are themes, not industries, so they ride the theme column).
 *
 * CHIP COUNTS are the page's own measure, in ONE unit across every node:
 * the articles that ever mentioned the topic's keywords (the registry's
 * articles_total; an L1 group sums its topics — an article naming two of
 * them counts for each). The news tree's tagged-article counts are not
 * kept: no tag exists for the page-owned groups, and the page reads talk
 * by keyword, not by the article's single industry tag.
 */
import type { IndustryNode, NewsTopic, SectorNode, StrategyNode } from "@shared/types";
import { NEWS_UNCLASSIFIED_ID } from "@/lib/api-client";
import { TOPIC_KIND, refKey } from "./topicFormat";

/** The page-owned L1 groups (their ids are namespaced — never a catalog
 *  id): the market-state word families and the macro themes. */
const TOPIC_GROUPS: ReadonlyArray<{
  kind: number;
  id: string;
  label: string;
}> = [
  { kind: TOPIC_KIND.market_state, id: "TOPIC_MARKET_STATE", label: "Market state" },
  { kind: TOPIC_KIND.theme, id: "TOPIC_THEME", label: "Theme" },
];

export interface TopicTree {
  /** The LEFT column's L1 groups (industry classification + 未分类). */
  sectors: SectorNode[];
  /** The RIGHT column's L1 groups (strategy classification + the
   *  page-owned Market state / Theme groups). */
  strategies: StrategyNode[];
  /** The topic behind an L2 node, by the node's industry_id. */
  topicByNodeId: Map<string, NewsTopic>;
  /** The L2 node of a topic, by the topic's refKey. */
  nodeByKey: Map<string, IndustryNode>;
  /** The L1 label of a topic's group, by the topic's refKey. */
  groupLabelByKey: Map<string, string>;
}

/** One L2 member of a group: a topic, plus the news tree's own node when
 *  the topic sits in the classification (a page-owned topic has none). */
interface Member {
  topic: NewsTopic;
  node?: IndustryNode;
}

/** The registry's article total (NULL reads 0). */
function articlesOf(topic: NewsTopic): number {
  return topic.articles_total ?? 0;
}

/** The L2 node id: a classification node keeps its industry_id; a
 *  page-owned one is its kind and code (an unclassified keyword industry
 *  still carries a real industry_id). */
function nodeIdOf(m: Member): string {
  if (m.node != null) return m.node.industry_id;
  return m.topic.industry_id
    ?? `${m.topic.topic_kind}:${m.topic.category_code ?? ""}`;
}

function toNode(m: Member): IndustryNode {
  const id = nodeIdOf(m);
  return {
    industry_id: id,
    industry_label: m.node?.industry_label ?? m.topic.label,
    // a page-owned node's pick key is derived from its id
    industry_slug: m.node?.industry_slug ?? `topic-${id.toLowerCase()}`,
    count: articlesOf(m.topic),
    items: [],
  };
}

/**
 * Build the two-column tree. `classification` is the news corpus's LEFT
 * column (the industry classification as L1 groups, GET /api/news/themes)
 * and `strategyClassification` its RIGHT column (GET
 * /api/news/strategy-themes); `topics` the panel's registry; `kinds` the
 * Category row's pick (NULL = every kind) — a group outside the kinds is
 * dropped, so the nav can never lead the trending list into an empty
 * scope.
 */
export function buildTopicTree(
  classification: readonly SectorNode[],
  strategyClassification: readonly SectorNode[],
  topics: readonly NewsTopic[],
  kinds: readonly number[] | null,
): TopicTree {
  const inKind = kinds == null
    ? topics
    : topics.filter((t) => kinds.includes(t.topic_kind));

  const industryById = new Map(
    inKind
      .filter((t) => t.topic_kind === TOPIC_KIND.industry && t.industry_id != null)
      .map((t) => [t.industry_id as string, t]),
  );
  const catalogIds = new Set(
    [...classification, ...strategyClassification]
      .flatMap((s) => s.industries.map((i) => i.industry_id)),
  );

  const sectors: SectorNode[] = [];
  const strategies: StrategyNode[] = [];
  const topicByNodeId = new Map<string, NewsTopic>();
  const nodeByKey = new Map<string, IndustryNode>();
  const groupLabelByKey = new Map<string, string>();
  /** Add one group — and index its topics — unless it holds none. The
   *  member and its node travel as one pair through the count-desc sort. */
  const add = (
    into: SectorNode[],
    sectorId: string,
    sectorLabel: string,
    members: Member[],
  ): void => {
    if (members.length === 0) return;
    const pairs = members
      .map((m) => ({ m, node: toNode(m) }))
      .sort((a, b) =>
        b.node.count - a.node.count
        || a.node.industry_label.localeCompare(b.node.industry_label));
    into.push({
      sector_id: sectorId,
      sector_label: sectorLabel,
      count: pairs.reduce((sum, p) => sum + p.node.count, 0),
      industries: pairs.map((p) => p.node),
    });
    for (const { m, node } of pairs) {
      topicByNodeId.set(node.industry_id, m.topic);
      nodeByKey.set(refKey(m.topic), node);
      groupLabelByKey.set(refKey(m.topic), sectorLabel);
    }
  };

  // LEFT 1. the industry classification's groups, each keeping only the
  //         nodes a keyword topic maps onto
  for (const sector of classification) {
    const members: Member[] = sector.industries.flatMap((node) => {
      const topic = industryById.get(node.industry_id);
      return topic ? [{ topic, node }] : [];
    });
    add(sectors, sector.sector_id, sector.sector_label, members);
  }
  // RIGHT 3. the strategy classification's groups, same filter
  for (const sector of strategyClassification) {
    const members: Member[] = sector.industries.flatMap((node) => {
      const topic = industryById.get(node.industry_id);
      return topic ? [{ topic, node }] : [];
    });
    add(strategies, sector.sector_id, sector.sector_label, members);
  }

  // LEFT 2. the keyword industries outside the classification
  add(
    sectors,
    NEWS_UNCLASSIFIED_ID,
    "未分类",
    inKind
      .filter((t) =>
        t.topic_kind === TOPIC_KIND.industry
        && t.industry_id != null
        && !catalogIds.has(t.industry_id))
      .map((topic) => ({ topic })),
  );

  // RIGHT 4. the market-state word families and the macro themes
  for (const g of TOPIC_GROUPS) {
    add(
      strategies,
      g.id,
      g.label,
      inKind.filter((t) => t.topic_kind === g.kind).map((topic) => ({ topic })),
    );
  }

  return { sectors, strategies, topicByNodeId, nodeByKey, groupLabelByKey };
}
