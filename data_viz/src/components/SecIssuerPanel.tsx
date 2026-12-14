/**
 * SecIssuerPanel — collapsible security-issuer panel (WHO ISSUES the
 * selected security) shared by the DataViz ETF (EtfMarginPanel) and Stock
 * (StockPanel) baseline panels — the who-ISSUES mirror of SecHoldersTable
 * (the who-HOLDS side).
 *
 * Data: /api/sec-issuers?code=… — stats.sec_issuers joined via
 * stats.sec_classification.issuer_id (ETF: the fund manager, e.g. 南方 /
 * 华夏; stock: the listed company; indices and uncurated codes carry no
 * issuer — the panel says so).
 *
 * Mirrors the shared expansion-panel contract of SecHoldersTable:
 * controlled `open`/`onToggle`, optional `hideButton` + lifted
 * `refreshKey`/`onLoadingChange` so parent panels can place the Issuer
 * toggle on the same horizontal button row as Composition / Holders.
 *
 * Visual style matches SecHoldersTable via expanded-table-styles (primary
 * header, zebra-free single body row).
 */
import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { Business as BusinessIcon } from "@mui/icons-material";
import RefreshButton from "@/components/RefreshButton";
import { fetchSecIssuer, invalidateSecIssuerCache } from "@/lib/api-client";
import {
  expandedTableBodyCellSx,
  expandedTableBodyRowSx,
  expandedTableContainerSx,
  expandedTableHeadCellSx,
} from "@/shared/styles/expanded-table-styles";
import type { IssuerInfo, IssuerResponse } from "@shared/types";

/** Stable color per issuer type (`label_dim` domain `sec_owner_type`;
 *  the issuer registry itself only uses codes 0-6). Same palette as the
 *  holder tables so an entity class keeps its hue across panels. */
const ISSUER_TYPE_COLORS: Record<number, string> = {
  0: "#4472c4", // fund_manager — blue
  1: "#e07b39", // broker — orange
  2: "#5fb3a1", // asset_manager — teal
  3: "#70ad47", // insurance — green
  4: "#9e5fc1", // bank — purple
  5: "#8c8c8c", // company — grey
  6: "#b3b3b3", // other — light grey
};

/** Readable display labels for `label_dim` domain `sec_owner_type`
 *  (fallback when the row carries no decoded label). */
const ISSUER_TYPE_LABELS: Record<number, string> = {
  0: "Fund mgr",
  1: "Broker",
  2: "Asset mgmt",
  3: "Insurance",
  4: "Bank",
  5: "Company",
  6: "Other",
};

interface Props {
  /** Security code — bare ETF ("510300") or suffixed/bare stock ("600000.SS"). */
  code: string;
  /** Controlled open state — lifted to parent so ChartCard grows to fit. */
  open: boolean;
  onToggle: () => void;
  /** When true, the toggle + refresh buttons are owned by the parent panel's
   *  shared button row. Defaults to false (standalone mode). */
  hideButton?: boolean;
  /** External refresh key owned by parent when hideButton=true. */
  refreshKey?: number;
  /** Parent loading-state notifications (hideButton mode). */
  onLoadingChange?: (loading: boolean) => void;
}

export default function SecIssuerPanel({
  code,
  open,
  onToggle,
  hideButton = false,
  refreshKey: externalRefreshKey,
  onLoadingChange,
}: Props) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<IssuerResponse | null>(null);
  const [internalRefreshKey, setInternalRefreshKey] = useState(0);
  const refreshKey = externalRefreshKey ?? internalRefreshKey;

  const onLoadingChangeRef = useRef(onLoadingChange);
  onLoadingChangeRef.current = onLoadingChange;

  // Reset state whenever the security code changes so a previous
  // ETF/stock's issuer never flashes.
  useEffect(() => {
    setData(null);
    setError(null);
    setLoading(false);
  }, [code]);

  // Fetch on open (and on refreshKey bump) — one small payload.
  useEffect(() => {
    if (!open || !code) return;
    let cancelled = false;
    setLoading(true);
    onLoadingChangeRef.current?.(true);
    setError(null);
    fetchSecIssuer(code)
      .then((resp) => {
        if (cancelled) return;
        setData(resp);
        setLoading(false);
        onLoadingChangeRef.current?.(false);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        setLoading(false);
        onLoadingChangeRef.current?.(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, code, refreshKey]);

  const handleRefresh = () => {
    invalidateSecIssuerCache(code);
    setInternalRefreshKey((k) => k + 1);
  };

  const issuer = data?.issuer ?? null;
  const isBusy = loading;

  return (
    <Box>
      {!hideButton && (
        <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, flexWrap: "wrap" }}>
          <Button
            size="small"
            variant="outlined"
            startIcon={<BusinessIcon />}
            onClick={onToggle}
            sx={{ fontSize: "0.7rem", textTransform: "none", mt: 0.5 }}
          >
            {open ? "Hide Issuer" : "Issuer"}
          </Button>
          {open && (
            <RefreshButton
              onClick={handleRefresh}
              loading={isBusy}
              size="tiny"
              tooltip={`Refresh issuer for ${code}`}
            />
          )}
        </Box>
      )}

      {open && (
        <Box sx={{ mt: 1 }}>
          {loading && !data && (
            <Stack direction="row" spacing={1} alignItems="center">
              <CircularProgress size={16} />
              <Typography variant="caption" color="text.secondary">
                Loading security issuer…
              </Typography>
            </Stack>
          )}
          {error && (
            <Alert severity="error" sx={{ py: 0.5, mb: 0.5 }}>
              {error}
            </Alert>
          )}
          {data && !issuer && !loading && (
            <Stack direction="row" spacing={1} alignItems="center">
              <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem" }}>
                No issuer registered for {code} — indices have none; stocks / ETFs get
                one from builds.sec_info (sec_issuers.json).
              </Typography>
              {isBusy && <CircularProgress size={14} />}
            </Stack>
          )}
          {data && issuer && (
            <>
              {/* Header line: table title + summary + in-flight spinner */}
              <Stack
                direction="row"
                spacing={1}
                alignItems="center"
                sx={{ mb: 0.5 }}
                flexWrap="wrap"
                useFlexGap
              >
                <Typography variant="subtitle2" sx={{ fontSize: "0.78rem", fontWeight: 700 }}>
                  Issuer
                </Typography>
                <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem" }}>
                  who issues {code}
                </Typography>
                {isBusy && <CircularProgress size={14} />}
              </Stack>
              <IssuerTable issuer={issuer} />
            </>
          )}
        </Box>
      )}
    </Box>
  );
}

/** The issuer registry row as a one-row table (name / type / aliases / legal names). */
function IssuerTable({ issuer }: { issuer: IssuerInfo }) {
  const typeLabel = issuer.type != null
    ? (ISSUER_TYPE_LABELS[issuer.type] ?? issuer.type_label)
    : issuer.type_label;
  const typeColor = issuer.type != null
    ? (ISSUER_TYPE_COLORS[issuer.type] ?? "#b3b3b3")
    : undefined;
  return (
    <TableContainer sx={expandedTableContainerSx(160)}>
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell sx={expandedTableHeadCellSx}>Issuer</TableCell>
            <TableCell sx={expandedTableHeadCellSx}>Type</TableCell>
            <TableCell sx={expandedTableHeadCellSx}>Aliases</TableCell>
            <TableCell sx={expandedTableHeadCellSx}>Full names</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          <TableRow sx={expandedTableBodyRowSx(0)}>
            <TableCell sx={{ ...expandedTableBodyCellSx, whiteSpace: "normal", minWidth: 160 }}>
              <Stack direction="row" spacing={0.5} alignItems="center" flexWrap="wrap" useFlexGap>
                <span>{issuer.name}</span>
                <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.62rem" }}>
                  {issuer.issuer_id}
                </Typography>
              </Stack>
            </TableCell>
            <TableCell sx={expandedTableBodyCellSx}>
              {typeLabel ? (
                <Chip
                  label={typeLabel}
                  size="small"
                  sx={{
                    height: 20,
                    fontSize: "0.68rem",
                    bgcolor: typeColor ? `${typeColor}33` : undefined,
                  }}
                />
              ) : (
                "—"
              )}
            </TableCell>
            <TableCell sx={{ ...expandedTableBodyCellSx, whiteSpace: "normal" }}>
              {issuer.aliases.length > 0 ? issuer.aliases.join(" / ") : "—"}
            </TableCell>
            <TableCell sx={{ ...expandedTableBodyCellSx, whiteSpace: "normal" }}>
              {issuer.full_names.length > 0 ? issuer.full_names.join(" / ") : "—"}
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </TableContainer>
  );
}
