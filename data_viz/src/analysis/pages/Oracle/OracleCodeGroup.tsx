/**
 * OracleCodeGroup — one security's hindsight-oracle panel: the pivot
 * chart (close curve + the shared buy/sell marker layer ON the local
 * extremes), the action-mix summary chips, and the latest pivots table
 * (the shared OraclePivotsTable). ONE fetchOracleSeries call feeds all
 * three.
 */
import { Alert, Box, Chip, Paper, Stack, Typography } from "@mui/material";
import { useChartData } from "@/shared/charts/base-chart";
import { fetchOracleSeries, type OracleSecType } from "@/lib/api-client";
import OracleDecisionChart from "./OracleDecisionChart";
import OraclePivotsTable from "./OraclePivotsTable";

interface Props {
  code: string;
  name: string;
  secType: OracleSecType;
}

export default function OracleCodeGroup({ code, name, secType }: Props) {
  const { data, loading, error } = useChartData(
    () => fetchOracleSeries(code, secType),
    [code, secType],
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
          {name}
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
      <OracleDecisionChart data={data} loading={loading} />
      <Box sx={{ mt: 1.5 }}>
        <OraclePivotsTable rows={data?.rows ?? []} />
      </Box>
    </Paper>
  );
}
