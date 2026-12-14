/**
 * OracleDebtCurveGroup — the Oracle page's DEBT panel: ONE ChinaBond
 * curve's hindsight-oracle panels over its published tenors. The nav's
 * debt pick is the CURVE (static.debt_classification) — the TENOR is the
 * NAV's Tenor next-level row (2026-12-01, user-directed "move Tenor to
 * classification nav debt scope as the next level filter"; the shell —
 * SecCodesPageShell — owns the pick and passes it down; the panel's own
 * chip row is gone), default the 10Y where present; each
 * tenor fetches its oracle series for the 'cgb_10y'-shape key through
 * GET /api/analysis/oracle/series?sec_type=debt. The SERIES is the
 * yield; the stored actions are in BOND terms per the house debt axiom
 * (buy at a yield local HIGH — the bond cheap; sell at a yield local
 * LOW — the bond rich; the pipeline feeds the engine the inverted
 * yield), so the chart draws the yield curve with buy markers at yield
 * highs and sell markers at yield lows (the yield variant's relabels),
 * and the pivots table's Close column reads the pivot-date yield.
 */
import { useMemo } from "react";
import { Alert, Box, Chip, Paper, Stack, Typography } from "@mui/material";
import { useChartData } from "@/shared/charts/base-chart";
import { defaultDebtTenor } from "@/shared/components/sec-nav";
import { fetchOracleSeries } from "@/lib/api-client";
import OracleDecisionChart from "./OracleDecisionChart";
import OraclePivotsTable from "./OraclePivotsTable";

interface Props {
  /** The curve key (static.debt_classification.code — 'cgb' shape). */
  code: string;
  name: string;
  /** The curve's oracle-registered tenor tokens (the codes endpoint). */
  tenors: string[];
  /** The picked tenor — the NAV's Tenor row owns the pick (the shell
   *  passes its effective pick; null falls back to the 10Y / the first
   *  registered tenor). */
  tenor: string | null;
}

export default function OracleDebtCurveGroup({ code, name, tenors, tenor }: Props) {
  const activeTenor = useMemo(
    () => tenor ?? defaultDebtTenor(tenors),
    [tenor, tenors],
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
