/**
 * preCheckTip — the data pre-check's session lists as one tooltip
 * string: the probed window and table slices, the absent sessions, and
 * which of them have a final source csv. Shared by the board's queue
 * rows (BoardRow) and the merged schedule panel's no-need service rows
 * (MaintainerSchedulePanel) — both carry the reading behind a
 * pre-check verdict in the tooltip.
 */
import type { OrchestrationBoardTask } from "@/lib/api-client/monitor";

function mmdd(dates: string[] | undefined): string {
  return (dates ?? []).map((s) => s.slice(5)).join(", ");
}

export function preCheckTip(task: OrchestrationBoardTask): string {
  const d = task.missingDetail;
  if (d == null) return "";
  return [
    `pre-check (${d.kind ?? "?"}) ${d.from ?? ""} .. ${d.to ?? ""}`,
    (d.tables ?? []).length > 0 ? `tables: ${(d.tables ?? []).join(", ")}` : null,
    (d.missing?.length ?? 0) > 0 ? `absent: ${mmdd(d.missing)}` : null,
    (d.csv_present?.length ?? 0) > 0 ? `csv staged: ${mmdd(d.csv_present)}` : null,
    (d.csv_missing?.length ?? 0) > 0 ? `no final csv: ${mmdd(d.csv_missing)}` : null,
    ...Object.entries(d.slice_missing ?? {}).map(
      ([table, list]) => `${table} lacks ${mmdd(list)}`,
    ),
    d.error ?? null,
  ]
    .filter((s): s is string => s != null && s !== "")
    .join("\n");
}
