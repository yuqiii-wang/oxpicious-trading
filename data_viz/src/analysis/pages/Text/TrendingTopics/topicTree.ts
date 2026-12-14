/**
 * topicTree — the page's unified classification tree: EVERY topic is an L2
 * "Industry" chip (the Topic picker merged into the Industry row,
 * 2026-12-13 — user-directed "merge topic to industry").
 *
 * The skeleton is the news corpus's own classification (the AI Market
 * Sentiments QA page's News scope: sector → industry beside strategy →
 * theme), flattened into ONE column of L1 groups because a topic IS an
 * industry here whatever column it was classified in. The news tree's
 * nodes that no keyword topic maps onto drop out, and three page-owned
 * groups complete the topic universe:
 *
 *   1. the classification's groups, in the tree's own order — 金融,
 *      科技, … (the sector column), then its broad / strategy / dividend /
 *      region / overseas groups — 宽基, 策略, … (the strategy column);
 *   2. 未分类 — the keyword industries with no classification row (PORT,
 *      POWER_EQUIP, STRAT_MICRO): the same "outside the security
 *      classification" bucket the registry reports for them;
 *   3. Market state and Theme — the kw_market word families and the
 *      kw_theme macro themes (no classification membership at all).
 *
 * CHIP COUNTS are the page's own measure, in ONE unit across every node:
 * the articles that ever mentioned the topic's keywords (the registry's
 * articles_total; an L1 group sums its topics — an article naming two of
 * them counts for each). The news tree's tagged-article counts are not
 * kept: no tag exists for the page-owned groups, and the page reads talk
 * by keyword, not by the article's single industry tag.
 */
import type { IndustryNode, NewsTopic, SectorNode } from "@shared/types";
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
  /** The L1 groups, in nav order; each holds only its topics as L2 nodes. */
  sectors: SectorNode[];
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
 * Build the unified tree. `classification` is the news corpus's
 * classification as ONE list of L1 groups (the sector column, then the
 * strategy column); `topics` the panel's registry; `kinds` the Category
 * row's pick (NULL = every kind) — a group outside the kinds is dropped,
 * so the nav can never lead the trending list into an empty scope.
 */
export function buildTopicTree(
  classification: readonly SectorNode[],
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
    classification.flatMap((s) => s.industries.map((i) => i.industry_id)),
  );

  const sectors: SectorNode[] = [];
  const topicByNodeId = new Map<string, NewsTopic>();
  const nodeByKey = new Map<string, IndustryNode>();
  const groupLabelByKey = new Map<string, string>();
  /** Add one group — and index its topics — unless it holds none. The
   *  member and its node travel as one pair through the count-desc sort. */
  const add = (sectorId: string, sectorLabel: string, members: Member[]): void => {
    if (members.length === 0) return;
    const pairs = members
      .map((m) => ({ m, node: toNode(m) }))
      .sort((a, b) =>
        b.node.count - a.node.count
        || a.node.industry_label.localeCompare(b.node.industry_label));
    sectors.push({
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

  // 1. the classification's groups, each keeping only the nodes a keyword
  //    topic maps onto
  for (const sector of classification) {
    const members: Member[] = sector.industries.flatMap((node) => {
      const topic = industryById.get(node.industry_id);
      return topic ? [{ topic, node }] : [];
    });
    add(sector.sector_id, sector.sector_label, members);
  }

  // 2. the keyword industries outside the classification
  add(
    NEWS_UNCLASSIFIED_ID,
    "未分类",
    inKind
      .filter((t) =>
        t.topic_kind === TOPIC_KIND.industry
        && t.industry_id != null
        && !catalogIds.has(t.industry_id))
      .map((topic) => ({ topic })),
  );

  // 3. the market-state word families and the macro themes
  for (const g of TOPIC_GROUPS) {
    add(
      g.id,
      g.label,
      inKind.filter((t) => t.topic_kind === g.kind).map((topic) => ({ topic })),
    );
  }

  return { sectors, topicByNodeId, nodeByKey, groupLabelByKey };
}
