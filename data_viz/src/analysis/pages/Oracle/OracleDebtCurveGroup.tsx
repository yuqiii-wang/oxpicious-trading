/**
 * OracleDebtCurveGroup — the Oracle page's DEBT panel: ONE ChinaBond
 * curve's hindsight-oracle panels over its published tenors. The nav's
 * debt pick is the CURVE (static.debt_classification) — the tenor is
 * the panel's own chip row (the Debt cards' rule, the
 * DebtCurveSignalPanel precedent), default the 10Y where present; each
 * tenor fetches its oracle series for the 'cgb_10y'-shape key through
 * GET /api/analysis/oracle/series?sec_type=debt. The SERIES is the
 * yield; the stored actions are in BOND terms per the house debt axiom
 * (buy at a yield local HIGH — the bond cheap; sell at a yield local
 * LOW — the bond rich; the pipeline feeds the engine the inverted
 * yield), so the chart draws the yield curve with buy markers at yield
 * highs and sell markers at yield lows (the yield variant's relabels),
 * and the pivots table's Close column reads the pivot-date yield.
 */
import { useMemo, useState } from "react";
import { Alert, Box, Chip, Paper, Stack, Typography } from "@mui/material";
import { useChartData } from "@/shared/charts/base-chart";
import { fetchOracleSeries } from "@/lib/api-client";
import OracleDecisionChart from "./OracleDecisionChart";
import OraclePivotsTable from "./OraclePivotsTable";

interface Props {
  /** The curve key (static.debt_classification.code — 'cgb' shape). */
  code: string;
  name: string;
  /** The curve's oracle-registered tenor tokens (the codes endpoint). */
  tenors: string[];
}

export default function OracleDebtCurveGroup({ code, name, tenors }: Props) {
  // The tenor pick (the Debt cards' rule): page-owned chips, default
  // the 10Y where present.
  const [pickedTenor, setPickedTenor] = useState<string | null>(null);
  const activeTenor = useMemo(
    () =>
      pickedTenor ?? (tenors.includes("10y") ? "10y" : tenors[0] ?? null),
    [pickedTenor, tenors],
  );
  const seriesCode = activeTenor ? `${code}_${activeTenor}` : null;

  const { data, loading, error } = useChartData(
    async () => (seriesCode ? fetchOracleSeries(seriesCode, "debt") : null),
    [seriesCode],
  );

  const buys = data ? data.rows.filter((r) => r.action === "buy").length : 0;
  const sells = data ? data.rows.filter((r) => r.action === "sell").length : 0;

  return (
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Stack direction="row" spacing={1} alignItems="baseline" sx={{ mb: 1 }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>
          {code}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {name} — the yield-curve oracle (buy at a yield local high, sell
          at a yield local low — the bond actions)
        </Typography>
        {data && (
          <Stack direction="row" spacing={0.5} sx={{ ml: "auto" }}>
            <Chip size="small" color="success" variant="outlined"
              label={`buys ${buys}`} />
            <Chip size="small" color="error" variant="outlined"
              label={`sells ${sells}`} />
          </Stack>
        )}
      </Stack>

      {/* ---- Tenor chips (the Debt cards' rule — the pick is the curve,
          the tenor is the chip row) ---- */}
      {tenors.length > 0 && (
        <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, flexWrap: "wrap", mb: 1 }}>
          <Typography
            variant="caption"
            component="span"
            sx={{ fontSize: "0.65rem", minWidth: 88, color: "primary.main", fontWeight: 700 }}
          >
            Tenor
          </Typography>
          {tenors.map((t) => {
            const active = activeTenor === t;
            return (
              <Chip
                key={t}
                label={t}
                size="small"
                clickable
                color={active ? "primary" : "default"}
                variant={active ? "filled" : "outlined"}
                onClick={() => setPickedTenor(t)}
                sx={{ fontSize: "0.7rem", height: 22 }}
              />
            );
          })}
        </Box>
      )}

      {error && (
        <Alert severity="error" sx={{ mb: 1 }}>
          Failed to load oracle pivots: {error}
        </Alert>
      )}
      <OracleDecisionChart data={data} loading={loading} scope="yield" />
      <Box sx={{ mt: 1.5 }}>
        <OraclePivotsTable
          rows={data?.rows ?? []}
          valueLabel="Yield"
          windowLabel={"20-row-window ([date-10, date+10]; one action "
            + "per side / 20 rows — the low-vol curves' density cap)"}
        />
      </Box>
    </Paper>
  );
}
