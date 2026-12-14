/**
 * CustomRulesPanel — the RULES surface of the Signals Custom page
 * (ABOVE the chart), the § 0 template's rules surface: ONE row per
 * rule — the (sub signal · trend · regime · action) grammar of the
 * Short-Term Movs panel (the 2026-12-11 cell migration, user-directed
 * "migrate to Sub signal Action Valid trend regime Bar Evidence Entry
 * aligned to short term movs", then the same day "in simple, no
 * trend, just all"). The CONSTANT rule sits in the columns — the STM
 * column set — and the knowledge plus the measured evidence in the
 * row's EXPANSION (the shared KeyValueTable spec sheet, the
 * page-specific expansion precedent). Built on the shared
 * ExpandedTable + SignalActionChip + the shared cell-context kit
 * (TrendChip / RegimeWord / tickDotItem — the same pieces
 * SignalRulesPanel renders). BOTH context axes stamp the CONSTANT
 * pooled 'all' (the sparse-population convention: the fixed
 * definition measures ONE population per (sub signal, action) — the
 * fires' own trend rides the history panel as context). The tier
 * fires AS DEFINED: is_valid is the signal tier's side bar restated
 * INFORMATIONALLY (never a gate — "—" only reads as not-passed,
 * including a rule with no fires yet).
 *
 * THE NO JUMP ROWS (2026-12-13, sub type 6604 — `isNoJumpParams`): the
 * NO-ACTION rule reads differently in the same columns — the Action
 * chip carries the rule's fixed negative confidence (NO BUY / NO
 * SELL), Valid is the rule's OWN premise (the next extreme came near
 * at least ×lift_min as often as on the other days), Evidence is the
 * near-extreme rate, and the expansion carries the measured cost of
 * acting + the 2-YEAR AUDIT that set the bar in place of a confidence
 * ladder.
 *
 * THE ONE-SIDED NO-ACTION ROWS (2026-12-13, sub types 6605..6609 —
 * `isOneSidedNoActionParams`): the same columns again — the Action chip
 * is the ONE declined side (NO BUY or NO SELL), Valid is the no-action
 * tier's own reading (the declined action measured a loss on this
 * code's marked days over ≥ 10 measured days), Evidence is that
 * measurement, and the expansion carries the line's bars, what acting
 * measured and the study record (the resolution rule, every shipped
 * cell, the negatives) in place of a confidence ladder.
 */
import { useCallback, useMemo } from "react";
import { Box, Paper, Typography, useTheme } from "@mui/material";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import KeyValueTable from "@/shared/components/key-value-table";
import { SignalActionChip } from "@/shared/components/signal-action";
import { regimeAccentColor } from "@/shared/charts/regimeBands";
import {
  TREND_COLOR,
  RegimeWord,
  TrendChip,
} from "@/shared/components/signal-code-trend/cellContext";
import { tickDotItem } from "@/shared/components/signal-code-trend/tickDotItem";
import type { CustomRule } from "@shared/types";
import {
  customBarWord,
  customConfidenceWord,
  customDeclinedWord,
  customEvidenceWord,
  customNoActionActingWord,
  customNoActionFactorRows,
  customNoActionStudyRows,
  customNoActionValidWord,
  customNoJumpActingWord,
  customNoJumpAuditRows,
  customNoJumpValidWord,
  customRuleKey,
  customRuleName,
  customStretchWord,
  customTierWord,
  isNoActionParams,
  isNoJumpParams,
  isOneSidedNoActionParams,
  noJumpLeg,
} from "./customMeta";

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

  const nSubs = useMemo(
    () => new Set(rules.map((r) => r.signal_sub_type)).size,
    [rules],
  );
  const nValid = useMemo(
    () => rules.filter((r) => r.is_valid).length,
    [rules],
  );
  const asOf = useMemo(
    () =>
      rules.reduce<string | null>(
        (acc, r) => r.params?.performance?.through ?? acc,
        null,
      ),
    [rules],
  );

  const handleRowClick = useCallback(
    (r: CustomRule) => {
      const key = customRuleKey(r);
      onExpandedKeyChange(expandedKey === key ? null : key);
    },
    [expandedKey, onExpandedKeyChange],
  );

  const columns = useMemo<ExpandedTableColumn<CustomRule>[]>(() => {
    const muted = { color: "text.secondary" } as const;
    const trendDot = tickDotItem(
      (v) => theme.palette[TREND_COLOR[v] ?? "secondary"].main,
    );
    const regimeDot = tickDotItem((v) => regimeAccentColor(v));

    // the Evidence cell of a NO JUMP row: its jump days, then the
    // near-extreme rate at the proof horizon (the rule's premise) and
    // its lift against the other days
    const noJumpEvidence = (r: CustomRule) => {
      const p = r.params;
      const m = p?.performance;
      const leg = noJumpLeg(p, p?.near_days);
      return (
        <Box component="span" sx={{ whiteSpace: "nowrap" }}>
          <Box component="span" sx={{ mr: 0.75 }}>
            n={m?.n ?? 0} jump days
          </Box>
          {leg?.rate != null && (
            <Box
              component="span"
              sx={{
                fontWeight: 600,
                color: r.is_valid
                  ? theme.palette.success.main
                  : "text.secondary",
                mr: 0.75,
              }}
            >
              next {leg.days}d {(leg.rate * 100).toFixed(1)}%
            </Box>
          )}
          {leg?.lift != null && (
            <Box component="span" sx={{ color: "text.secondary" }}>
              ×{leg.lift.toFixed(2)}
            </Box>
          )}
        </Box>
      );
    };

    return [
      {
        key: "sub",
        label: "Sub signal",
        render: (r) => (
          <Box component="span" sx={{ whiteSpace: "nowrap", fontWeight: 600 }}>
            {customRuleName(r)}
            {r.params?.kind != null && (
              <Box
                component="span"
                sx={{ color: "text.secondary", ml: 0.5, fontSize: "0.7rem" }}
              >
                {" "}· {String(r.params.kind)}
              </Box>
            )}
          </Box>
        ),
      },
      {
        key: "action",
        label: "Action",
        info: "The rule side's action. The No Action family's rows are "
          + "the NO-ACTION reading of the same actions — NO BUY / NO "
          + "SELL (advice against the action on the day the rule marks, "
          + "never the inverse action): No Jump declines BOTH sides of a "
          + "jump day, a one-sided rule its ONE side.",
        render: (r) => (
          <SignalActionChip
            action={r.action}
            confidence={isNoActionParams(r.params) ? (r.params?.confidence_bp ?? 100) : 100}
            rejected={false}
          />
        ),
      },
      {
        key: "valid",
        label: "Valid",
        align: "center",
        info: "The signal tier's side bar restated INFORMATIONALLY: ✓ = "
          + "the cell's own measured forward return (dir_ave) cleared its "
          + "side's bar (buy ≥ 0.25% / sell ≥ 0%). NEVER a gate — the "
          + "Custom tier fires as defined regardless; — only reads as "
          + "not-passed (a cell with no fires yet reads — too). The No "
          + "Jump rule (✓ premise) reads its OWN premise instead: this "
          + "code's next jump day came within 5 traded rows at least ×2 "
          + "as often as on its other days, over ≥ 10 jump days. A "
          + "one-sided No Action rule (✓ reading) reads the no-action "
          + "tier's own instead: this code's declined action measured a "
          + "loss over ≥ 10 marked days; — also reads when this code has "
          + "fewer (a market-wide state stamps few days per code; the "
          + "pooled record rides the row's expansion).",
        render: (r) =>
          r.is_valid ? (
            <Box
              component="span"
              sx={{
                color: theme.palette.success.main,
                fontWeight: 700,
                whiteSpace: "nowrap",
              }}
            >
              ✓
              {isNoActionParams(r.params) && (
                <Box
                  component="span"
                  sx={{ color: "text.secondary", fontWeight: 400, ml: 0.5 }}
                >
                  {isOneSidedNoActionParams(r.params) ? "reading" : "premise"}
                </Box>
              )}
            </Box>
          ) : (
            <Box component="span" sx={{ color: "text.disabled" }}>
              —
            </Box>
          ),
      },
      {
        key: "trend",
        label: "trend",
        align: "center",
        info: "The tier does NOT split by trend — its bar is a fixed "
          + "definition, one population per (sub signal, action) — so "
          + "every row stamps the POOLED 'all' axis (the sparse "
          + "populations' convention on the Short-Term Movs panel). "
          + "The fires' own trend state shows in the history panel.",
        filter: {
          type: "ticks",
          value: (r) => r.trend,
          renderItem: trendDot,
        },
        render: (r) => <TrendChip trend={r.trend} />,
      },
      {
        key: "regime",
        label: "regime",
        align: "center",
        info: "The tier is REGIME-FREE — its bar is a fixed definition, "
          + "nothing varies by regime — so every row stamps the POOLED "
          + "'all' axis (the regime-free families' convention on the "
          + "Short-Term Movs panel).",
        filter: {
          type: "ticks",
          value: (r) => r.regime_state,
          renderItem: regimeDot,
        },
        render: (r) => <RegimeWord regime={r.regime_state} />,
      },
      {
        key: "bar",
        label: "Bar",
        info: "The trigger fires on a small-body day under this bar of "
          + "the body's own trailing σ (shifted 1 — the day never sets "
          + "its own bar); the deacceleration rule and the No Action "
          + "family fire BEYOND their bar instead (the big-gap day / the "
          + "close-to-close jump day — the one-sided rules resolve the "
          + "same jump day by its prior knowledge; No Panic Sell reads "
          + "the close's distance below its EMA6). The qualifying "
          + "stretch's semantics ride the row's expansion (the stretch "
          + "row).",
        render: (r) => (
          <Box component="span" sx={{ whiteSpace: "nowrap", fontSize: "0.72rem" }}>
            {r.params?.kind ? customBarWord(r.params) : "—"}
          </Box>
        ),
      },
      {
        key: "evidence",
        label: "Evidence",
        info: "Informational (no gate — the tier fires as defined): "
          + "this CELL's own n / sign-aligned forward-blend mean / hit "
          + "rate over the fired signals whose 20d future is realized. "
          + "A No Jump row's = its jump days, how often the next jump "
          + "day came within 5 traded rows (next 5d) and its lift "
          + "against the code's other days — the rule's premise on this "
          + "security. A one-sided No Action row's = its marked days and "
          + "what the DECLINED action measured on them (the rule's own "
          + "reading — colored by it: a loss supports the advice).",
        render: (r) => {
          if (isNoJumpParams(r.params)) {
            return r.params?.performance?.n === 0 || r.params?.performance == null
              ? <Box component="span" sx={muted}>no jump days yet</Box>
              : noJumpEvidence(r);
          }
          if (isOneSidedNoActionParams(r.params)) {
            const m = r.params?.performance;
            if (m == null || m.n === 0) {
              return <Box component="span" sx={muted}>no marked days yet</Box>;
            }
            const dirAve = m.dir_ave_pct;
            return (
              <Box component="span" sx={{ whiteSpace: "nowrap" }}>
                <Box component="span" sx={{ mr: 0.75 }}>
                  n={m.n} NO {customDeclinedWord(r.params)}
                </Box>
                {dirAve != null && (
                  <Box
                    component="span"
                    sx={{
                      fontWeight: 600,
                      color: dirAve < 0
                        ? theme.palette.success.main
                        : theme.palette.error.main,
                      mr: 0.75,
                    }}
                  >
                    {dirAve < 0 ? "▼ " : "▲ "}
                    {dirAve.toFixed(2)}%
                  </Box>
                )}
                {m.hit_rate != null && (
                  <Box component="span" sx={{ color: "text.secondary" }}>
                    hit {(m.hit_rate * 100).toFixed(0)}%
                  </Box>
                )}
              </Box>
            );
          }
          const m = r.params?.performance;
          const dirAve = m?.dir_ave_pct;
          const empty = m == null || m.n === 0;
          return (
            <Box component="span" sx={{ whiteSpace: "nowrap" }}>
              {empty ? (
                <Box component="span" sx={muted}>no fires yet</Box>
              ) : (
                <>
                  {m!.n > 0 && (
                    <Box component="span" sx={{ mr: 0.75 }}>n={m!.n}</Box>
                  )}
                  {dirAve != null && (
                    <Box
                      component="span"
                      sx={{
                        fontWeight: 600,
                        color: dirAve >= 0
                          ? theme.palette.success.main
                          : theme.palette.error.main,
                        mr: 0.75,
                      }}
                    >
                      {dirAve >= 0 ? "▲ " : "▼ "}
                      {dirAve.toFixed(2)}%
                    </Box>
                  )}
                  {m!.hit_rate != null && (
                    <Box component="span" sx={{ color: "text.secondary" }}>
                      hit {(m!.hit_rate * 100).toFixed(0)}%
                    </Box>
                  )}
                </>
              )}
            </Box>
          );
        },
      },
      {
        key: "entry",
        label: "Entry",
        render: (r) => (
          <Box component="span" sx={{ ...muted, fontSize: "0.72rem" }}>
            {r.rule_entry.replace(/Rule$/, "")}
          </Box>
        ),
      },
    ];
  }, [theme]);

  const expandedContent = useCallback(
    (r: CustomRule) => {
      const p = r.params;
      const gate = p?.gate;
      const noJump = isNoJumpParams(p);
      const oneSided = isOneSidedNoActionParams(p);
      // the whole NO ACTION family (No Jump + the one-sided rules): the
      // fixed negative no-action confidence, the previous-extreme
      // spacing, no confidence ladder
      const noAction = noJump || oneSided;
      const panic = p?.kind === "no_panic_sell";
      const isDeaccel = p?.kind === "ema6_slope_deacceleration"
        || p?.kind === "ema6_slope_drop";
      return (
        <Box sx={{ p: 1 }}>
          <KeyValueTable
            rows={[
              { label: "meaning", value: p?.condition ?? "—" },
              {
                label: "row",
                value: `${customRuleName(r)} · ${r.action} · trend `
                  + `${r.trend} · regime ${r.regime_state} (both axes `
                  + "pooled — one population per sub signal × action)",
              },
              {
                label: "valid",
                value: noJump
                  ? customNoJumpValidWord(p)
                  : oneSided
                  ? customNoActionValidWord(p)
                  : gate
                  ? `informational side bar — the measured dir_ave vs `
                    + `${gate.dir_ave_bar}% · ${gate.passed ? "passed" : "not passed"}`
                  : "—",
              },
              {
                label: "bar",
                value: p?.kind ? customBarWord(p) : "—",
              },
              {
                label: "stretch",
                value: p?.kind ? customStretchWord(p) : "—",
              },
              {
                label: "value",
                value: panic
                  ? "the close's distance BELOW its EMA6 in % "
                    + `(signal_reference = ${-(p.factors?.below_ema_pct ?? -3)} — `
                    + "the fires sit BEYOND the bar, excess positive)"
                  : noAction
                  ? "the jump day's close-to-close gap in σ units "
                    + `(signal_reference = ${p.gap_bar ?? 4.5} — the fires `
                    + "sit BEYOND the bar, excess positive)"
                  : isDeaccel
                  ? "the trigger day's gap in σ units "
                    + `(signal_reference = ${p?.gap_bar ?? 1.0} `
                    + "— the fires sit BEYOND the bar, excess "
                    + "positive)"
                  : "the trigger day's gap in σ units "
                    + `(signal_reference = ${p?.gap_bar ?? 0.6} `
                    + "— fires sit under the bar, excess negative)",
              },
              {
                label: "machinery",
                value: "one rule per (sub signal · trend · regime · "
                  + "action), both context axes pooled — fired as "
                  + "defined: no measured gate or pooled verdict (the "
                  + "Custom tier; Valid is the informational side-bar "
                  + "reading, never a suppressor"
                  + (noJump
                    ? " — the No Jump rule's Valid is its own premise"
                    : oneSided
                    ? " — a one-sided No Action rule's Valid is its own "
                      + "measured-harm reading"
                    : "")
                  + ")",
              },
              {
                label: "measured",
                value: p?.performance
                  ? customEvidenceWord(p)
                  : "—",
              },
              // the side's confidence ladder (MFE20 basis 2026-12-13):
              // the design sentence, then one row per strength tier —
              // weak → strong by code; a No Action row has no ladder —
              // the fixed no-action marker, then No Jump's: what acting
              // on a jump day measured + the 2-year audit that set the
              // bar; a one-sided rule's: what the declined action
              // measured + the line's bars + the study record
              noAction
                ? {
                    label: "confidence",
                    value: `no measured tier — every ${customRuleName(r)} fire `
                      + `records the fixed NO ACTION marker ${p?.confidence_bp ?? "−150"}bp `
                      + `(a severity hint, not an edge): the chip reads NO `
                      + `${r.action.toUpperCase()} — advice against the action, `
                      + "never the inverse action",
                  }
                : p?.confidence
                ? {
                    label: "confidence",
                    value: customConfidenceWord(),
                  }
                : null,
              ...(noAction
                ? []
                : (p?.confidence?.tiers ?? []).map((t) => ({
                    label: `tier ${t.code}`,
                    value: customTierWord(t),
                  }))),
              ...(noJump
                ? [
                    {
                      label: "acting on it",
                      value: customNoJumpActingWord(p, r.action),
                    },
                    ...(p?.audit
                      ? customNoJumpAuditRows(p.audit).map(([label, value]) => ({
                          label,
                          value,
                        }))
                      : []),
                  ]
                : oneSided
                ? [
                    {
                      label: "acting on it",
                      value: customNoActionActingWord(p),
                    },
                    ...customNoActionFactorRows(p).map(([label, value]) => ({
                        label,
                        value,
                      })),
                    ...customNoActionStudyRows(p).map(([label, value]) => ({
                        label,
                        value,
                      })),
                  ]
                : []),
            ]}
          />
        </Box>
      );
    },
    [],
  );

  return (
    <Paper variant="outlined" sx={{ p: 1.25 }}>
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ display: "block", mb: 0.75, px: 0.5 }}
      >
        Custom rules · {nSubs} sub signal{nSubs === 1 ? "" : "s"} ·{" "}
        {rules.length} rule{rules.length === 1 ? "" : "s"} · {nValid} valid
        (side-bar / no-action reading — the tier still fires as defined) ·
        measured through {asOf ?? "—"} — one per (sub · action), trend +
        regime pooled &apos;all&apos;; click a row for the rule&apos;s
        knowledge and its measured evidence
      </Typography>
      <ExpandedTable
        columns={columns}
        rows={rules}
        rowKey={customRuleKey}
        maxHeight={320}
        enableFilters
        filterScopeDeps={[rules]}
        onRowClick={handleRowClick}
        expandedRowKey={expandedKey}
        expandedContent={expandedContent}
        emptyState={
          <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
            No custom rules on record for this code.
          </Typography>
        }
      />
    </Paper>
  );
}
