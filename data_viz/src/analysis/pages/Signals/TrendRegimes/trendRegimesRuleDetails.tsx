/**
 * trendRegimesRuleDetails — the shared RULE DETAILS render of the Trends & Regimes
 * page (pure over a TrendRegimesRule row — module scope so the rules panel
 * passes it identity-stable into ExpandedTable's expandedContent). The
 * signal-code-trend kit's `ruleDetails` grammar (the Valuation / Risks
 * twins): ONE prose sentence (the rule document's meaning) over
 * KeyValueTable token rows — one per dimension (underlying · evidence ·
 * each day state · null state · evaluation · duration audit · entry) —
 * with the latest day's context as the captioned second section: the
 * state in force, the rows it has held, each state's days and share, and
 * each state's run-duration audit (2026-12-16 — the trailing-5y
 * completed runs' mean / std / ±2σ / p80 + the live run's reading).
 */
import type { ReactNode } from "react";
import { Box } from "@mui/material";

import type { TrendRegimesRule } from "@shared/types";
import KeyValueTable, {
  type KeyValueRow,
  MeaningLine,
} from "@/shared/components/key-value-table";
import { fmtDateTime } from "@/shared/datetime";
import TrendRegimesStateChip from "./TrendRegimesStateChip";
import { auditWord, fmtDays, fmtDaysSmart, fmtPctile, fmtShare, fmtSigmaBand } from "./trendRegimesMeta";

/** The rule's details — the meaning, the construction tokens, and the
 *  latest day's context section. */
export function trendRegimesRuleDetails(r: TrendRegimesRule): ReactNode {
  const doc = r.document;
  const domain = doc?.underlying.label_domain;
  const hasParams = Object.keys(r.params).length > 0;

  const construction: Array<KeyValueRow | null> = [
    doc
      ? {
          label: "underlying",
          value: `${doc.underlying.label} · ${doc.underlying.table}.${doc.underlying.column} [${doc.underlying.label_domain}] · owner ${doc.underlying.owner}`,
        }
      : null,
    ...(doc?.underlying.evidence.map((e) => ({
      label: `evidence · ${e.label}`,
      value: `${e.column} (${e.unit}) — ${e.note}`,
    })) ?? []),
    ...(doc?.reading.states.map((s) => ({
      label: `state · ${s.label}`,
      value: (
        <Box
          component="span"
          sx={{ display: "inline-flex", alignItems: "center", gap: 0.75 }}
        >
          <TrendRegimesStateChip labelDomain={domain} state={s.label} />
          {s.meaning}
        </Box>
      ),
    })) ?? []),
    doc ? { label: "null state", value: doc.reading.null_state } : null,
    { label: "params", value: hasParams ? JSON.stringify(r.params) : "none" },
    doc
      ? {
          label: "evaluation",
          value: `${doc.evaluation.kind} · recomputed ${String(doc.evaluation.recomputed)} · ${doc.evaluation.stride} stride · ${doc.evaluation.measures.join(" · ")} · history ${doc.evaluation.history}`,
        }
      : null,
    {
      label: "duration audit",
      value:
        `trailing ${r.audit_window_days}d of the underlying's newest row (the 5y ` +
        `cap) · the completed same-state runs' mean / sample σ / ±2σ / p80 · ` +
        `the live run never in its own reference · the top-20% flag needs ≥5 runs`,
    },
    {
      label: "entry",
      value: `${r.rule_entry} · emitted ${fmtDateTime(r.updated_at)}`,
    },
  ];

  // the latest day's context: the state in force, the rows it has held,
  // then each state's days and share
  const latest: Array<KeyValueRow | null> = r.latest == null
    ? [
        {
          label: "latest day",
          value: "no underlying rows on record for this security",
        },
      ]
    : [
        {
          label: "latest day",
          value: (
            <Box
              component="span"
              sx={{ display: "inline-flex", alignItems: "center", gap: 0.75 }}
            >
              <TrendRegimesStateChip labelDomain={domain} state={r.latest.state} />
              {r.latest.date}
            </Box>
          ),
        },
        { label: "run", value: `${r.latest.run_days} row(s) with this state` },
        ...(r.duration_audit.find((s) => s.state === r.latest?.state)
          ?.live_pct != null
          ? [
              {
                label: "run audit",
                value: `${fmtPctile(
                  r.duration_audit.find((s) => s.state === r.latest?.state)
                    ?.live_pct ?? null,
                )} of the state's completed runs${
                  r.duration_audit.find((s) => s.state === r.latest?.state)
                    ?.live_top20
                    ? " — top 20%: past the typical end"
                    : ""
                }`,
              },
            ]
          : []),
        ...r.states.map((s) => ({
          label: `share · ${s.state}`,
          value: `${s.days} day(s) · ${fmtShare(s.share)}`,
        })),
        ...r.duration_audit.map((s) => ({
          label: `audit · ${s.state}`,
          value:
            `n${s.n_runs} · ${auditWord(s)}` +
            (s.median_days != null ? ` · median ${fmtDaysSmart(s.median_days)}` : "") +
            ` · ±1σ ${fmtSigmaBand(s.mean_days, s.std_days, 1)}` +
            (s.live_days != null
              ? ` · live ${fmtDays(s.live_days)} at ${fmtPctile(s.live_pct)}`
              : ""),
        })),
      ];

  return (
    <Box sx={{ p: 1, px: 1.5 }}>
      {doc?.meaning
        ? <MeaningLine>{doc.meaning}</MeaningLine>
        : <MeaningLine>(the pipeline has not built this rule yet)</MeaningLine>}
      <KeyValueTable rows={construction} />
      <KeyValueTable
        rows={latest}
        caption={`day context — latest (through ${r.latest?.date ?? "—"})`}
      />
    </Box>
  );
}
