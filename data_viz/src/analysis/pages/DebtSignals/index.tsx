/**
 * Debt Signals page (default export) — /analysis/signals/debt.
 *
 * An EMPTY placeholder card (2026-11-29): no debt signal family exists in
 * analysis_signals yet, so the page carries no nav and no charts. The bond
 * classification tree that used to ride here moved back into the nav's
 * Index / ETF modes (bond indices and bond ETFs are ordinary securities
 * again); the nav's "debt" mode now navigates ChinaBond yield curves — the
 * future universe of the debt signal families. Research backlog for those
 * families (2026-11-29 study round):
 *   • yield-vs-index correlation (股债跷跷板) — measured on the 10 study
 *     indices over 2020-2026: same-day corr(return, Δ10Y) ≈ +0.21 for SSE
 *     Composite (stocks up → yields up), but REGIME-SHIFTING — +0.25..0.39
 *     in 2020 / 2023-2025, ≈0 in 2021-22 and 2026 YTD; the 1Y end ≈ 0, the
 *     30Y end strongest; no exploitable lead/lag (s=0 is the peak).
 *   • trend/MA rules on yields — the academically robust bond factor
 *     (time-series momentum in bond futures, Moskowitz-Ooi-Pedersen 2012).
 *   • RSI on YIELDS — applied by sell-side to treasury futures, but the
 *     side flips vs bond prices (RSI>70 on yield = bond prices weak);
 *     per-tenor parameters; volume-weighted composites beat plain RSI.
 *   • curve structure / carry / policy anchoring / 股债性价比 — the
 *     derived inputs already exist in analysis.debt_* (the Analysis →
 *     Debt tab); a future family composes them rather than re-deriving.
 */
import { Box, Card, CardContent, Typography } from "@mui/material";

export default function DebtSignalsPage() {
  return (
    <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
      <Card variant="outlined" sx={{ maxWidth: 760, width: "100%" }}>
        <CardContent>
          <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
            Debt (债券) — study in progress
          </Typography>
          <Typography variant="body2" color="text.secondary">
            No debt signal family yet.
          </Typography>
        </CardContent>
      </Card>
    </Box>
  );
}
