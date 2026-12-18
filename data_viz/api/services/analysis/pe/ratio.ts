/**
 * PE ratio vs benchmark — getPeRatio, one asset's daily PE-ratio series
 * (analysis.pe_ratio, computed by the pe stage — the weekly
 * analysis.pe_and_dividends.pe process)
 * against the benchmark's own daily PE series (analysis.pe, the SSE
 * Composite 000001). The two series share the benchmark's date axis so
 * the UI can plot the ratio and the benchmark level over ONE shared
 * time window (the ratio card's main + footer plots).
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import { codeVariants } from "@api/lib/classify-etf";
import { LABEL_CODE } from "@api/services/infra/label-codes";
import { stripped } from "@api/services/analysis/_shared";
import type { PeRatioResponse, PeRatioRow } from "@shared/types";
import { normalizeSecType, queryLatestName } from "./_shared.js";

// The ratio benchmark — the table's business definition, mirrored from
// the benchmark_code / benchmark_sec_type DDL DEFAULTs of
// database/sql/analysis/pe_ratio.sql (and the pe_ratio py constants).
// The query reads it by name from analysis.pe (sec_type index), not
// from the ratio table, so the benchmark series exists even before a
// code has ratio rows.
const PE_RATIO_BENCHMARK_CODE = "000001";

interface DbRatioRow extends QueryResultRow {
  date: Date | string;
  benchmark_pe: number | null;
  pe_ratio: number | null;
}

// ----------------------------------------------------------------------------
//  getPeRatio — one asset's daily PE-vs-benchmark series. Drives from the
//  benchmark's own analysis.pe dates (the ratio rows can only exist there)
//  and LEFT JOINs analysis.pe_ratio on the request's (sec_type, code)
//  variants — one row per benchmark date, NULL pe_ratio where the
//  security has no ratio that day. The SELECT lives in the sql view
//  data_viz/api/services/analysis/pe/ratio/ratio.
// ----------------------------------------------------------------------------
export async function getPeRatio(
  rawCode: string,
  rawSecType: string | undefined | null,
): Promise<PeRatioResponse> {
  const secType = normalizeSecType(rawSecType);
  const target = stripped(rawCode);

  const [ratioRows, nameRows] = await Promise.all([
    querySqlView<DbRatioRow>(
      "data_viz/api/services/analysis/pe/ratio/ratio",
      {
        codes: codeVariants(target),
        sec_type: LABEL_CODE.sec_type[secType],
        benchmark_sec_type: LABEL_CODE.sec_type.index,
        benchmark_code: PE_RATIO_BENCHMARK_CODE,
      },
    ),
    queryLatestName("index", [PE_RATIO_BENCHMARK_CODE]),
  ]);

  const rows: PeRatioRow[] = ratioRows
    .map((r) => ({
      date: formatDate(r.date),
      peRatio: toNum(r.pe_ratio),
      benchmarkPe: toNum(r.benchmark_pe),
    }))
    // Drop trailing benchmark-free days (a NULL pe_ratio with a non-null
    // benchmark_pe is a real ratio gap and stays; a row with NEITHER
    // value contributes nothing to either plot).
    .filter((r) => r.peRatio != null || r.benchmarkPe != null);

  return {
    code: target,
    secType,
    benchmarkCode: PE_RATIO_BENCHMARK_CODE,
    benchmarkName: nameRows[0]?.name ?? "",
    rows,
  };
}
