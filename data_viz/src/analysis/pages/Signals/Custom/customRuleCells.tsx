/**
 * customRuleCells — the CUSTOM tier's own cell renderers of the rules
 * table (2026-12-14, user-directed "for custom signals to get
 * refactored to reference short term movs rules"): the per-column
 * OVERRIDES the page passes into the SHARED SignalRulesPanel (whose
 * Short-Term Movs defaults render every other column). Moved verbatim
 * out of the former parallel CustomRulesPanel column set — the
 * three-branch Valid/Evidence/Bar keyed on the params kind (the gap /
 * EMA6 rules' side-bar reading, No Jump's own premise, the one-sided
 * No Action rules' measured-harm reading) and the rules table's
 * expansion (the page-specific KeyValueTable spec sheet with the
 * confidence ladder / No Jump audit / one-sided study rows).
 */
import { useMemo, type ReactNode } from "react";
import { Box, type Theme } from "@mui/material";
import { regimeAccentColor } from "@/shared/charts/regimeBands";
import type { ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import KeyValueTable from "@/shared/components/key-value-table";
import { SignalActionChip } from "@/shared/components/signal-action";
import { TREND_COLOR } from "@/shared/components/signal-code-trend/cellContext";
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

/** The CUSTOM tier's per-column overrides over the shared panel's STM
 *  defaults — the columns whose `info` and / or `render` are the
 *  tier's own. */
export function useCustomColumnOverrides(
  theme: Theme,
): Partial<
  Record<
    | "sub"
    | "action"
    | "valid"
    | "trend"
    | "regime"
    | "bar"
    | "evidence"
    | "entry",
    Partial<ExpandedTableColumn<CustomRule>>
  >
> {
  return useMemo(() => {
    const trendDot = tickDotItem(
      (v) => theme.palette[TREND_COLOR[v] ?? "secondary"].main,
    );
    const regimeDot = tickDotItem((v) => regimeAccentColor(v));
    const muted = { color: "text.secondary" } as const;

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

    return {
      sub: {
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
      action: {
        info: "No Action rows read NO BUY / NO SELL — advice against "
          + "the action, never the inverse (No Jump: both sides; a "
          + "one-sided rule: its one side).",
        render: (r) => (
          <SignalActionChip
            action={r.action}
            confidence={isNoActionParams(r.params) ? (r.params?.confidence_bp ?? 100) : 100}
            rejected={false}
          />
        ),
      },
      valid: {
        info: "Informational, never a gate (the tier fires as defined): "
          + "✓ = the cell's dir_ave cleared its side bar (buy ≥ 0.25% / "
          + "sell ≥ 0%); No Jump ✓ = its premise; one-sided ✓ = the "
          + "declined action's measured loss.",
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
      trend: {
        info: "Pooled 'all' — one population per (sub, action); the "
          + "fires' own trend rides the history panel.",
        filter: {
          type: "ticks",
          value: (r) => r.trend,
          renderItem: trendDot,
        },
      },
      regime: {
        info: "Pooled 'all' — the tier is regime-free.",
        filter: {
          type: "ticks",
          value: (r) => r.regime_state,
          renderItem: regimeDot,
        },
      },
      bar: {
        info: "The day gauge vs its bar (σ / %) — gap rules fire under, "
          + "deacceleration / No Action beyond. Full params in the "
          + "expansion.",
        render: (r) => (
          <Box component="span" sx={{ whiteSpace: "nowrap", fontSize: "0.72rem" }}>
            {r.params?.kind ? customBarWord(r.params) : "—"}
          </Box>
        ),
      },
      evidence: {
        info: "The cell's own n / blend / hit. No Jump: jump days + "
          + "next-5d rate ×lift. One-sided: the declined action's "
          + "return (a loss renders green — it supports the advice).",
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
      entry: {
        render: (r) => (
          <Box component="span" sx={{ ...muted, fontSize: "0.72rem" }}>
            {r.rule_entry.replace(/Rule$/, "")}
          </Box>
        ),
      },
    };
  }, [theme]);
}

/** The rules table's expansion — the page-specific KeyValueTable spec
 *  sheet (the shared ruleDetails renderer's page-level precedent): the
 *  meaning / row / valid / bar / stretch / value / machinery / measured
 *  rows, then the side's confidence ladder (MFE20 basis) — or, on a No
 *  Action row, the fixed no-action marker + what acting measured + the
 *  2-year audit (No Jump) / the line's bars + the study record
 *  (one-sided). */
export function customExpandedContent(r: CustomRule): ReactNode {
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
            value: `${customRuleName(r)} · ${r.action} · trend ${r.trend} `
              + `· regime ${r.regime_state} · pooled 'all'`,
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
              ? `below-EMA6 % vs ref ${-(p.factors?.below_ema_pct ?? -3)} · `
                + "fires beyond · excess +"
              : noAction || isDeaccel
              ? `σ gap vs ref ${p?.gap_bar ?? (noAction ? 4.5 : 1.0)} · `
                + "fires beyond · excess +"
              : `σ gap vs ref ${p?.gap_bar ?? 0.6} · fires under · excess −`,
          },
          {
            label: "machinery",
            value: "fired as defined · valid informational, never a gate"
              + (noJump ? " · premise" : oneSided ? " · own reading" : ""),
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
                value: `fixed NO ACTION ${p?.confidence_bp ?? "−150"}bp `
                  + `(marker, not an edge) · chip NO ${r.action.toUpperCase()}`,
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
}

/** The Custom tier's rules-table row key ("sub|trend|action" — the
 *  regime axis is the constant pooled 'all'). */
export const customCellKey = customRuleKey;
