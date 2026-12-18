/**
 * CustomRulesPanel — the RULES surface of the Signals Custom page
 * (ABOVE the chart), the § 0 template's rules surface. Rendered THROUGH
 * the SHARED SignalRulesPanel (2026-12-14, user-directed "for custom
 * signals to get refactored to reference short term movs rules"): the
 * STM column set — Sub signal / Action / Valid / trend / regime / Bar /
 * Evidence / Entry, the ticks filters, the header-tooltips grammar, the
 * ExpandedTable wiring — is the shared panel's; this page passes the
 * tier's own pieces as the family overrides (customRuleCells): the
 * three-branch Valid / Evidence / Bar (the gap rules' side-bar reading,
 * No Jump's own premise, the one-sided No Action rules' measured-harm
 * reading), the rules-table expansion (the page-specific KeyValueTable
 * spec sheet — the page-level expansion precedent), the caption's
 * Custom words and the pooled-'all' cell key.
 *
 * ONE row per rule — the (sub signal · trend · regime · action)
 * grammar of the Short-Term Movs panel (the 2026-12-11 cell migration,
 * user-directed "migrate to Sub signal Action Valid trend regime Bar
 * Evidence Entry aligned to short term movs", then the same day "in
 * simple, no trend, just all"): BOTH context axes stamp the CONSTANT
 * pooled 'all' (the sparse-population convention — the retired options
 * families' shape; the fires' own trend rides
 * analysis.trend_days-backfilled custom_signals.trend as the history
 * panel's context chip only). The tier fires AS DEFINED: is_valid is
 * the signal tier's side bar restated INFORMATIONALLY (never a gate —
 * the tier still fires as defined; an n=0 rule reads "no fires yet").
 */
import { useTheme } from "@mui/material";
import { Typography } from "@mui/material";
import SignalRulesPanel from "@/shared/components/signal-code-trend/SignalRulesPanel";
import type { CustomRule } from "@shared/types";
import { customRuleKey } from "./customMeta";
import {
  customExpandedContent,
  useCustomColumnOverrides,
} from "./customRuleCells";

export interface CustomRulesPanelProps {
  /** The security's rule cells (already pick-filtered by the panel). */
  rules: CustomRule[];
  expandedKey: string | null;
  onExpandedKeyChange: (key: string | null) => void;
}

export default function CustomRulesPanel({
  rules,
  expandedKey,
  onExpandedKeyChange,
}: CustomRulesPanelProps) {
  const theme = useTheme();
  const overrides = useCustomColumnOverrides(theme);
  return (
    <SignalRulesPanel<CustomRule>
      rules={rules}
      expandedKey={expandedKey}
      onExpandedKeyChange={onExpandedKeyChange}
      ruleKey={customRuleKey}
      asOfOf={(r) => r.params?.performance?.through}
      columnsOverride={overrides}
      expandedContent={customExpandedContent}
      captionTitle="Custom rules"
      captionCountNoun="rule"
      captionValidNote="(side-bar / no-action reading — the tier still fires as defined)"
      captionTail={
        "— one per (sub · action), trend + regime pooled 'all'; click a "
        + "row for the rule's knowledge and its measured evidence"
      }
      emptyState={
        <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
          No custom rules on record for this code.
        </Typography>
      }
      highlightSelected={false}
    />
  );
}
