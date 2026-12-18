/**
 * MixEvidence — the structured breakdown of one MIXED-mode decision
 * (shared by every surface that shows a composite decision's evidence).
 *
 * Moved verbatim out of DecisionTable (2026-12-14) when the Forecast
 * page needed the same breakdown: a forecast scenario's decision row
 * carries the strategy's own ``__MIX__`` reason of the synthetic bar
 * (strategy.forecast_next_day.signal_reason), so ONE renderer serves the
 * trade_decision cells and the forecast rows alike. The render function
 * stays module-private — the component is the export.
 *
 * Shows each family's gate share, raw signal and net contribution as
 * colored bars. Buy/sell hues come from the theme palette — the same
 * source the shared SignalActionChip uses. Below the bars: the kernel
 * verdict (gate / history / amplification), then — when the blend wrote
 * them — the history's lagged cell readings, one row per descriptor they
 * read (any / count / total / mean / max), and one row per LIVE
 * CONTINUOUS DIM (every dim a rule: the valuation curves, the risk
 * curves, the position — the scalers of a fired decision) with the tilt
 * it added and the factor actually applied.
 */
import { Box, Typography, useTheme } from "@mui/material";
import type { Theme } from "@mui/material";
import type { ReactNode } from "react";
import {
  continuousTiltOf,
  fmtContinuousReading,
  fmtHistoryReading,
  fmtDimWeight,
  fmtTodayEvidence,
  groupHistoryReadings,
  type MixData,
} from "./mixReason";

const signed1 = (v: number): string => `${v >= 0 ? "+" : ""}${v.toFixed(1)}`;

const tiltText = (v: number): string => `tilt ${v >= 0 ? "+" : ""}${v.toFixed(2)}`;

/** One kernel-evidence row of the mix tooltip — a bold label and its
 *  monospace value, right-aligned and free to wrap. */
function EvidenceRow({ label, value }: { label: string; value: ReactNode }) {
  return (
    <Box
      sx={{
        mt: 0.5,
        display: "flex",
        justifyContent: "space-between",
        alignItems: "baseline",
        gap: 1.5,
        fontSize: "0.7rem",
      }}
    >
      <span style={{ fontWeight: 700, whiteSpace: "nowrap" }}>{label}</span>
      <span style={{ fontFamily: "monospace", color: "text.secondary", textAlign: "right" }}>
        {value}
      </span>
    </Box>
  );
}

/** Build a structured tooltip ReactNode for a mixed-mode decision (see
 *  the module doc). */
function renderMixTooltip(mix: MixData, theme: Theme): ReactNode {
  const buyColor = theme.palette.success.main;
  const sellColor = theme.palette.error.main;
  const maxAbs = Math.max(100, ...mix.algos.map((a) => Math.abs(a.c)));
  const kernel = mix.kernel ?? null;
  const explicit = kernel?.continuous ?? null;
  const historyGroups = groupHistoryReadings(kernel?.pot);
  // The factor actually applied to this decision's confidence — the
  // evidence's own key since the per-dim entries (a row recorded before
  // them carries it on the combined face).
  const scale = kernel?.scale ?? kernel?.today?.scale ?? null;
  return (
    <Box sx={{ p: 1, minWidth: 280, maxWidth: 360 }}>
      <Typography variant="caption" sx={{ fontWeight: 700, display: "block", mb: 1 }}>
        {mix.side} Composite Signal {mix.netted ? "(netted — algos disagreed)" : ""}
      </Typography>
      {mix.algos.map((a) => {
        // Bar width = |contribution| / maxAbs * 100%.
        const barWidth = Math.min(100, (Math.abs(a.n) / maxAbs) * 100);
        const isBuy = a.c > 0;
        const isSell = a.c < 0;
        const barColor = isBuy ? buyColor : isSell ? sellColor : "#9e9e9e";
        // A gate DIM entry (2026-12-15 — the individual custom rules
        // `custom:<sub_type>` and the co-fire dims
        // `compounding:<family>` beside the families) renders its label
        // muted: same contribution bar, a secondary face.
        const isDim = a.algo.includes(":");
        return (
          <Box key={a.algo} sx={{ mb: 0.75 }}>
            <Box sx={{ display: "flex", justifyContent: "space-between", fontSize: "0.7rem", mb: 0.25 }}>
              <span style={{ fontWeight: isDim ? 400 : 600, color: isDim ? "text.secondary" : undefined }}>
                {a.a}
              </span>
              <span style={{ color: "#9e9e9e" }}>
                w={Math.round(a.w * 100)}%
              </span>
            </Box>
            <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, fontSize: "0.68rem" }}>
              <span style={{ width: 32, color: isBuy ? buyColor : isSell ? sellColor : "#9e9e9e", fontWeight: 600 }}>
                {isBuy ? "BUY" : isSell ? "SELL" : "—"}
              </span>
              <Box sx={{ flex: 1, height: 8, bgcolor: "rgba(0,0,0,0.08)", borderRadius: 0.5, position: "relative" }}>
                <Box
                  sx={{
                    position: "absolute",
                    left: 0,
                    top: 0,
                    height: "100%",
                    width: `${barWidth}%`,
                    bgcolor: barColor,
                    borderRadius: 0.5,
                    opacity: 0.7,
                  }}
                />
              </Box>
              <span style={{ width: 48, textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                {a.c >= 0 ? "+" : ""}{a.c.toFixed(1)}
              </span>
              <span style={{ width: 48, textAlign: "right", fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>
                {a.n >= 0 ? "+" : ""}{a.n.toFixed(1)}
              </span>
            </Box>
          </Box>
        );
      })}
      <Box sx={{ mt: 1, pt: 0.5, borderTop: 1, borderColor: "divider", display: "flex", justifyContent: "space-between", fontSize: "0.7rem" }}>
        <span style={{ fontWeight: 700 }}>Blended Σ</span>
        <span style={{ fontWeight: 700, color: mix.blended >= 0 ? buyColor : sellColor }}>
          {mix.blended >= 0 ? "+" : ""}{mix.blended.toFixed(1)}
        </span>
      </Box>
      {kernel && (
        <EvidenceRow
          label={`kernel ${kernel.state}`}
          value={
            <>
              {`gate ${signed1(kernel.gate)}`}
              {" · hist "}{signed1(kernel.hist)}
              {" · amp "}{fmtDimWeight(kernel.amplify)}
            </>
          }
        />
      )}
      {/* The history's cells, one row per descriptor they read — a
          tensor kernel carries up to 100 cells, one line per descriptor
          keeps each row readable. */}
      {historyGroups.map((g) => (
        <EvidenceRow
          key={g.desc}
          label={`history · ${g.desc}`}
          value={g.readings.map(fmtHistoryReading).join(" ")}
        />
      ))}
      {explicit?.map((e) => (
        <EvidenceRow key={e.name} label={e.name} value={fmtContinuousReading(e)} />
      ))}
      {explicit && explicit.length > 0 && kernel && (
        <EvidenceRow
          label="continuous tilt"
          value={`${tiltText(continuousTiltOf(kernel))}${scale !== null ? ` · ×${scale.toFixed(2)}` : ""}`}
        />
      )}
      {/* A row recorded before the explicit per-kernel entries carries
          only the continuous kernels' combined face. */}
      {!explicit && kernel?.today && (
        <EvidenceRow
          label="continuous kernels"
          value={fmtTodayEvidence(kernel.today)}
        />
      )}
      <Typography variant="caption" sx={{ display: "block", mt: 0.5, color: "text.secondary", fontSize: "0.62rem" }}>
        c = raw signal_confidence (−100..+100); n = gate share × c (net contribution); muted rows are the gate's own dims (an individual custom rule, a co-fire signal)
        {kernel ? "; the gate alone fires the action (a gate under the dust threshold fires nothing) — an agreeing history amplifies it, a disagreeing gate nullifies it" : ""}
        {kernel?.pot
          ? "; history readings = the gate's families' signals on that lag day per side (any fired / signal count / total confidence / mean / max confidence) × the history's weight on the cell"
          : ""}
        {explicit || kernel?.today
          ? "; the continuous dims (every dim a rule — the valuation curves, the risk curves, the position) scale a fired decision (× the applied scale, kept within [threshold, 100] on its side) — they never fire a trade and never cancel one"
          : ""}
      </Typography>
    </Box>
  );
}

/** The breakdown as a component that reads the theme itself — a
 *  tooltip's title (the DecisionTable cells) or INLINE in a panel body
 *  (a forecast scenario's decision row), wherever a caller has a
 *  decision's parsed __MIX__ payload. */
export function MixEvidence({ mix }: { mix: MixData }) {
  const theme = useTheme();
  return <>{renderMixTooltip(mix, theme)}</>;
}
