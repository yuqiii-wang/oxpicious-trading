/**
 * Sec Issuers API service — the ISSUER of one security (the who-ISSUES
 * side: ETF fund manager / stock listed company) behind the stock/ETF
 * panels' Issuer expansion. The mirror of sec-holders.service.ts, which
 * serves the who-HOLDS side (stats.sec_holders / sec_holder_positions).
 *
 * Data: stats.sec_classification.issuer_id (logical, non-FK reference) →
 * stats.sec_issuers (builds.sec_info truncate + rebuild from
 * sec_issuers.json). `code` accepts any variant — the DB stores ETF codes
 * BARE and stock codes WITH exchange suffix, so the query matches both.
 */
import { queryRows } from "../../lib/db.js";
import { renderSqlView, sqlFrag } from "../../lib/sql-views.js";
import type { QueryResultRow } from "pg";
import { codeVariants, stripExchangeSuffix } from "../../lib/classify-etf.js";
import { labelDecodeSql } from "../infra/label-codes.js";
import type { IssuerInfo, IssuerResponse } from "../../../shared/types.js";

/** Match both bare (ETF) and suffixed (stock) forms regardless of whether
 *  the caller passed a bare or suffixed security code. */
function issuerCodeVariants(codeParam: string): string[] {
  const trimmed = codeParam.trim();
  const bare = stripExchangeSuffix(trimmed);
  return [...new Set([trimmed, ...codeVariants(bare)])];
}

interface DbIssuerRow extends QueryResultRow {
  issuer_id: string;
  name: string;
  type: number | null;
  type_label: string | null;
  aliases: string[] | null;
  full_names: string[] | null;
}

/** GET /api/sec-issuers?code=510300 — the security's issuer (null for
 *  indices and securities with no curated issuer row). */
export async function getIssuer(codeParam: string): Promise<IssuerResponse> {
  const { sql } = renderSqlView("data_viz/api/services/sec-issuers/issuer", {
    code_pred: sqlFrag("sc.code = ANY($1::text[])"),
    type_decode: sqlFrag(labelDecodeSql("sec_owner_type", "i.type")),
  });
  const rows = await queryRows<DbIssuerRow>(sql, [issuerCodeVariants(codeParam)]);
  const r = rows[0];
  const issuer: IssuerInfo | null = r
    ? {
        issuer_id: r.issuer_id,
        name: r.name,
        type: r.type ?? null,
        type_label: r.type_label,
        aliases: r.aliases ?? [],
        full_names: r.full_names ?? [],
      }
    : null;
  return { code: codeParam, issuer };
}
