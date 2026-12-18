/**
 * Market Crowdedness analysis page (default export).
 *
 * Thin wrapper over the shared codes-page shell
 * (@/analysis/pages/shared/SecCodesPageShell — the PE / Dividends /
 * MA-Spread page shape): the shell owns the SecNavShell chrome (sec_type
 * toggle · CodeSearchBar · Refresh + SecClassificationNav), the codes-list
 * fetch, the sector/industry vs strategy/theme filtering, and the
 * pagination.
 *
 *   • sec_type toggle exposes INDEX and INDUSTRY only (the pipeline's
 *     scope) — default index.
 *   • One card pair per code (CrowdednessCodeGroup): CrowdednessPanel
 *     (the daily crowdedness curve from analysis.market_crowdedness)
 *     and HotTechPanel (the hot stocks' typical technical profile from
 *     …_hot_tech, with the stat-switcher button group) — sharing the
 *     Hot set year select and one echarts.connect group (dataZoom time
 *     slider + hover sync).
 *   • The cap-size MODE group (2026-12-16; its own MODE row since
 *     2026-12-17, user-directed "the mode should be in a diff row rather
 *     than on the same row as scope"): 大盘 (the per-code view, today's
 *     behavior) | 中小盘 — the rotation study panel
 *     (SmallCapRotationPanel: the 中小盘 theme composite vs the
 *     large-cap AND broad-market comparators beside the crowd stats, from
 *     analysis.smallcap_rotation; index-level only, no stock-level
 *     analysis). Selecting 中小盘 replaces the codes area via the
 *     shell's contentOverride; the codes state just keeps idling.
 *
 *   • The 中小盘 mode is PAIR-driven (2026-12-17, user-directed "only
 *     need to show broadmarket and 中小盘 strategy/theme, disable other
 *     btns in classification nav; and enable pair selection in
 *     classification nav where only broadmarket vs 中小盘 are to select"):
 *     the nav runs the PAIR selection grain with a pick gate that admits
 *     ONLY the 中小盘 strategy theme and the 宽基/BROAD families — every
 *     other classification chip renders disabled. The theme leg is the
 *     pinned subject (the pipeline's own composite family); the broad
 *     leg is the picked 宽基 family and parameterizes the panel's
 *     BROADMARKET leg — the leg's equal-weight member-return composite
 *     rides back as leg_ret, so the chart plots BOTH picked curves. The
 *     SEED family is BROAD_SSE (上证): its flagship index 000001 上证指数
 *     IS the pipeline's stored broad-market comparator, so the seed pick
 *     sends NO industry override and the panel renders the stored series
 *     (2026-12-17 study: user-directed "should study small cap vs large
 *     cap, and small cap vs broadmarket index" — large cap = 沪深300,
 *     broadmarket = 上证指数, both pinned pipeline-side). Picking any
 *     OTHER 宽基 family (or an L3 index in one) overrides the broadmarket
 *     leg read-time. The L3 index row stays (2026-12-17, user-directed
 *     "on index scope, should also show index items beneath theme") — the
 *     picked family's member indices render beneath the theme row; the
 *     gate admits exactly the pair's two families, so out-of-scope index
 *     chips render disabled.
 *
 * The nav/codes universe is the FULL classification (stats.sec_classification
 * type='index' + stats.industry_identity entities), deliberately NOT
 * restricted to codes with analysis rows (the index side is the FULL
 * active classified index universe since 2026-10-31; codes without
 * analysis rows plot close + amount only).
 */
import { useState } from "react";
import { invalidateCacheForPrefix } from "@/lib/api-client";
import type { MarketCrowdednessSecType } from "@shared/types";
import type { PairNavEntry } from "@/shared/components/sec-classification/navDerived";
import type { NavNodeGate } from "@/shared/components/sec-classification/navGate";
import type { NavScopeGroup } from "@/shared/components/sec-classification/navScope";
import SecCodesPageShell from "@/analysis/pages/shared/SecCodesPageShell";
import {
  MARKET_CROWDEDNESS_THEMES_SOURCES,
  fetchMarketCrowdednessPageCodes,
} from "./navSources";
import { PAGE_SIZE } from "./constants";
import CrowdednessCodeGroup from "./CrowdednessCodeGroup";
import SmallCapRotationPanel from "./SmallCapRotationPanel";

/** The cap-size mode: large cap = the per-code crowdedness view (the
 *  page's original behavior); mid-small = the rotation study panel. */
type CapMode = "large" | "mid_small";
const CAP_MODE_GROUP_KEY = "cap_mode";
const SMALL_CAP_GROUP = "mc-crowdedness-smallcap";

// The pair's two families — the SAME identity constants the pipeline
// (analysis/smallcap_rotation/config.py) and the endpoint service pin:
// the theme leg is the pipeline's composite family; the broad leg's
// SEED is BROAD_SSE (上证) — its flagship 000001 上证指数 is the
// pipeline's stored broad-market comparator, so the seed pick sends no
// industry override (the stored series renders; any OTHER 宽基 pick
// overrides the broadmarket leg read-time).
const THEME_INDUSTRY_ID = "STRAT_MID_SMALL";
const BROAD_INDUSTRY_PREFIX = "BROAD_";
const DEFAULT_BROAD_INDUSTRY_ID = "BROAD_SSE";
/** The pick gate's tooltip on every out-of-scope chip. */
const PAIR_DISABLED_REASON =
  "中小盘 mode pairs the 中小盘 theme with one 宽基 (broad-market) family — other nodes are out of scope";

/** The 中小盘 pair gate: only the 中小盘 theme and the 宽基/BROAD
 *  families are pickable (position-independent — the shell's
 *  normalization fixes the roles: theme = subject, broad = benchmark). */
const midSmallGate: NavNodeGate = (pick) =>
  pick.industryId === THEME_INDUSTRY_ID ||
  pick.industryId.startsWith(BROAD_INDUSTRY_PREFIX);

export default function MarketCrowdednessPage() {
  const [capMode, setCapMode] = useState<CapMode>("large");
  const isMidSmall = capMode === "mid_small";

  // The shell's pair-channel mirror (the page observes the normalized
  // picks; the shell owns the state — see SecCodesPageShell's pairSeed).
  const [pairPicks, setPairPicks] = useState<PairNavEntry[]>([]);
  const broadLeg = pairPicks.find((e) =>
    e.industryId.startsWith(BROAD_INDUSTRY_PREFIX),
  );

  // The L3 index pick (the nav's code search state, resolved to its
  // family by the shell — see onNavCodeChange): an index in the 中小盘
  // theme overrides the SUBJECT leg, an index in a 宽基 family overrides
  // the BROAD leg — the panel renders the corresponding index's own
  // return series instead of the family composite.
  const [indexPick, setIndexPick] = useState<{
    code: string;
    name: string;
    industryId: string;
  } | null>(null);
  const subjectPick =
    indexPick && indexPick.industryId === THEME_INDUSTRY_ID ? indexPick : null;
  const benchPick =
    indexPick && indexPick.industryId.startsWith(BROAD_INDUSTRY_PREFIX)
      ? indexPick
      : null;

  const capScopeGroup: NavScopeGroup<CapMode> = {
    key: CAP_MODE_GROUP_KEY,
    options: [
      { value: "large", label: "大盘" },
      { value: "mid_small", label: "中小盘" },
    ],
    value: capMode,
    onChange: setCapMode,
  };

  return (
    <SecCodesPageShell
      title="Market Crowdedness"
      dataLabel="Market Crowdedness"
      backPath="/analysis/commons"
      backLabel="back to commons"
      subtitle={(headerLabel) =>
        `${headerLabel} — the market-crowdedness curve: how concentrated the pool's trading is in its hottest stocks, a percentile-normalized blend of concentration, flow change, co-movement and valuation vs the pool's own 1-year history.`}
      themesSources={MARKET_CROWDEDNESS_THEMES_SOURCES}
      secTypes={["index", "industry"]}
      defaultSecType="index"
      onInvalidateCache={() => {
        invalidateCacheForPrefix("/api/analysis/market-crowdedness/");
      }}
      fetchCodes={fetchMarketCrowdednessPageCodes}
      emptyNoun="classified entries"
      refreshTooltip="Refresh Market Crowdedness themes + codes + chart data (bypass cache)"
      errorPrefix="Market Crowdedness data"
      pageSize={PAGE_SIZE}
      extraModeGroups={[capScopeGroup]}
      selection={isMidSmall ? "pair" : undefined}
      pairSeed={
        isMidSmall
          ? {
              themeIndustryId: THEME_INDUSTRY_ID,
              broadIndustryId: DEFAULT_BROAD_INDUSTRY_ID,
            }
          : undefined
      }
      onPairEntriesChange={setPairPicks}
      onNavCodeChange={setIndexPick}
      isNodeAllowed={isMidSmall ? midSmallGate : undefined}
      disabledReason={isMidSmall ? PAIR_DISABLED_REASON : undefined}
      contentOverride={
        isMidSmall ? (
          <SmallCapRotationPanel
            group={SMALL_CAP_GROUP}
            // The seed family (BROAD_SSE) IS the stored broad-market
            // comparator's own family — its pick sends NO override so the
            // stored 上证指数 series renders; any other 宽基 pick overrides
            // the broadmarket leg read-time.
            benchmarkIndustry={
              broadLeg && broadLeg.industryId !== DEFAULT_BROAD_INDUSTRY_ID
                ? broadLeg.industryId
                : null
            }
            benchmarkLabel={
              benchPick
                ? `${benchPick.code} ${benchPick.name}`
                : broadLeg && broadLeg.industryId !== DEFAULT_BROAD_INDUSTRY_ID
                  ? (broadLeg.label ?? null)
                  : null
            }
            subjectCode={subjectPick?.code ?? null}
            subjectLabel={
              subjectPick ? `${subjectPick.code} ${subjectPick.name}` : null
            }
            benchmarkCode={benchPick?.code ?? null}
          />
        ) : null
      }
      renderCode={(c) => (
        // The shell wraps this in its own keyed Fragment; the group
        // renders the two cards as the two Stack children under it.
        <CrowdednessCodeGroup
          code={c.code}
          name={c.name}
          secType={c.secType as MarketCrowdednessSecType}
        />
      )}
    />
  );
}
