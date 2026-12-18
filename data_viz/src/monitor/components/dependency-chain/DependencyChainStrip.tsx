/**
 * DependencyChainStrip — the horizontal chain graph of a to-run queue
 * row's PREVIOUS DEPENDENCY tasks (2026-12-13, user-directed: clicking
 * a task in the to-run queue, besides the run-trend history, should
 * draw its dependency chain). Data is the maintainer's task plan read
 * through the to-run queue's own rule (GET
 * /api/monitor/orchestration/task-plan — the same evaluation the
 * board's "waits for" chips annotate with): every resolved
 * ``depends_on`` ancestor is a node, layered by its longest distance
 * from the task — deepest roots LEFT, the task itself RIGHT, data
 * flowing left → right. Each node's chip color is its LIVE plan state
 * (loaded / pending / running / resident), the tooltip its honest
 * why-line; a node the task still waits on (its data not loaded) gets
 * the solid "blocking" border.
 */
import { useMemo } from "react";
import Box from "@mui/material/Box";
import Chip from "@mui/material/Chip";
import CircularProgress from "@mui/material/CircularProgress";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import { fetchOrchestrationTaskPlan } from "@/lib/api-client/monitor";
import type { OrchestrationTaskPlanTask } from "@/lib/api-client/monitor";
import { useChartData } from "@/shared/charts/base-chart";

/** Chip color for one node's live plan state (the queue face's). */
function stateColor(state: string): "success" | "info" | "warning" | "default" {
  switch (state) {
    case "not_due":
      return "success"; // data present / within its window — loaded
    case "running":
      return "info";
    case "ready":
    case "waiting":
    case "held":
      return "warning"; // outstanding — data not loaded yet (held = an
      // active operator halt: the node queues until it lifts)
    default:
      return "default"; // resident | not_daily
  }
}

interface ChainNode {
  service: string;
  depth: number;
  row: OrchestrationTaskPlanTask | null;
  blocking: boolean;
}

export default function DependencyChainStrip({ service }: { service: string }) {
  const { data: plan, loading, error } = useChartData(
    () => fetchOrchestrationTaskPlan(),
    [service],
  );

  const { columns, taskRow, rootMissing } = useMemo(() => {
    // Normalize defensively: a maintainer on an older build omits
    // `depends_on` / `due_at`, and an unmapped payload would carry the
    // maintainer's snake_case keys — every read below must tolerate a
    // missing list (the route maps the contract; this is the backstop).
    const byService = new Map(
      (plan?.tasks ?? []).map((t) => [
        t.service,
        {
          ...t,
          waitingOn: t.waitingOn ?? [],
          dependsOn: t.dependsOn ?? [],
          dependentPrevTask: t.dependentPrevTask ?? [],
        },
      ]),
    );
    const taskRow = byService.get(service) ?? null;
    if (taskRow == null) {
      return { columns: [] as ChainNode[][], taskRow, rootMissing: plan != null };
    }
    // Longest-path layering over the ancestor closure (the task at
    // depth 0); the max-update terminates on a finite node set even
    // if a config cycle slipped through the graph's cycle breaker.
    const depth = new Map<string, number>([[service, 0]]);
    const visit = (svc: string) => {
      const row = byService.get(svc);
      for (const dep of row?.dependsOn ?? []) {
        const candidate = (depth.get(svc) ?? 0) + 1;
        if ((depth.get(dep) ?? -1) < candidate) {
          depth.set(dep, candidate);
          visit(dep);
        }
      }
    };
    visit(service);
    const byDepth = new Map<number, ChainNode[]>();
    for (const [svc, d] of depth) {
      if (svc === service) continue; // the task renders rightmost, alone
      const row = byService.get(svc) ?? null;
      const list = byDepth.get(d) ?? [];
      list.push({
        service: svc,
        depth: d,
        row,
        // The task still waits on this node's data (its own deps not
        // loaded / itself outstanding and unpicked).
        blocking: taskRow.waitingOn.includes(svc),
      });
      byDepth.set(d, list);
    }
    const columns = [...byDepth.keys()]
      .sort((a, b) => b - a) // deepest roots leftmost … task rightmost
      .map((d) =>
        (byDepth.get(d) ?? []).sort((a, b) => a.service.localeCompare(b.service)),
      );
    return { columns, taskRow, rootMissing: false };
  }, [plan, service]);

  if (loading) {
    return (
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, mb: 0.5 }}>
        <CircularProgress size={14} />
        <Typography variant="caption" color="text.secondary">
          dependency chain…
        </Typography>
      </Box>
    );
  }
  if (error != null) {
    return (
      <Typography variant="caption" color="text.secondary" sx={{ mb: 0.5, display: "block" }}>
        dependency chain unavailable — {error}
      </Typography>
    );
  }
  if (taskRow == null) {
    return (
      <Typography variant="caption" color="text.secondary" sx={{ mb: 0.5, display: "block" }}>
        {rootMissing
          ? "outside the nightly chain's task graph — no dependency chain"
          : "dependency chain…"}
      </Typography>
    );
  }

  const nodeChip = (node: ChainNode) => {
    const tip = node.row == null
      ? `${node.service} — outside the task graph`
      : `${node.service} · ${node.row.state}${node.row.reason ? ` — ${node.row.reason}` : ""}`;
    return (
      <Tooltip key={node.service} title={tip}>
        <Chip
          size="small"
          variant={node.blocking ? "filled" : "outlined"}
          color={node.row == null ? "default" : stateColor(node.row.state)}
          label={node.service}
          sx={{
            fontFamily: "monospace",
            fontSize: 11,
            maxWidth: 260,
            ...(node.blocking
              ? {}
              : node.row == null
                ? { borderStyle: "dashed" }
                : {}),
          }}
        />
      </Tooltip>
    );
  };

  return (
    <Box sx={{ mb: 0.5 }}>
      <Typography variant="caption" color="text.secondary" sx={{ display: "block" }}>
        Dependency chain — data flows left → right into{" "}
        <Box component="span" sx={{ fontFamily: "monospace" }}>
          {service}
        </Box>{" "}
        (live states, the to-run queue's rule; solid = still blocking):
      </Typography>
      <Box
        sx={{
          display: "flex",
          alignItems: "center",
          gap: 0.75,
          overflowX: "auto",
          py: 0.5,
        }}
      >
        {columns.map((column, i) => (
          <Box
            key={column[0]?.depth ?? i}
            sx={{ display: "flex", flexDirection: "column", gap: 0.25, flexShrink: 0 }}
          >
            {column.map(nodeChip)}
          </Box>
        )).flatMap((column, i) =>
          i === 0
            ? [column]
            : [
                <Typography key={`arrow-${i}`} sx={{ flexShrink: 0, color: "text.secondary", px: 0.25 }}>
                  →
                </Typography>,
                column,
              ],
        )}
        {/* The task itself, rightmost. */}
        <Typography sx={{ flexShrink: 0, color: "text.secondary", px: 0.25 }}>→</Typography>
        <Tooltip
          title={`${taskRow.service} · ${taskRow.state}${taskRow.reason ? ` — ${taskRow.reason}` : ""}`}
        >
          <Chip
            size="small"
            color={stateColor(taskRow.state)}
            variant={taskRow.waitingOn.length > 0 ? "filled" : "outlined"}
            label={service}
            sx={{ fontFamily: "monospace", fontSize: 11, fontWeight: 600, flexShrink: 0 }}
          />
        </Tooltip>
      </Box>
    </Box>
  );
}
