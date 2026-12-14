/**
 * Sec Holders API service — the holders-of-a-security feed behind the
 * Securities Holdings page's owners view (stocks' 前十大股东, ETFs'
 * 前十名基金份额持有人), and the holder-ENTITY feed behind the Entity page
 * (the registry entities' classification tree + one entity's positions
 * across securities over the report dates).
 *
 * Data: stats.sec_holders (the registry) + stats.sec_holder_positions
 * (builds.financial_report output) + the label_dim index decodes. `code`
 * accepts any variant — the DB stores ETF codes BARE and stock codes WITH
 * exchange suffix, so the queries match against both.
 */
import { queryRows } from "../../lib/db.js";
import { querySqlView, renderSqlView, sqlFrag } from "../../lib/sql-views.js";
import type { QueryResultRow } from "pg";
import { codeVariants, stripExchangeSuffix } from "../../lib/classify-etf.js";
import { LABEL_CODE, labelDecodeSql } from "../infra/label-codes.js";
import type {
  HolderEntityPosition,
  HolderEntityResponse,
  HolderReportsResponse,
  HoldersResponse,
  HolderListGroup,
  HolderRow as HolderRowPayload,
  SectorNode,
} from "../../../shared/types.js";

/** Match both bare (ETF) and suffixed (stock) forms regardless of whether
 *  the caller passed a bare or suffixed security code. */
function holderCodeVariants(codeParam: string): string[] {
  const trimmed = codeParam.trim();
  const bare = stripExchangeSuffix(trimmed);
  return [...new Set([trimmed, ...codeVariants(bare)])];
}

interface DbHolderReportRow extends QueryResultRow {
  code: string;
  report_date: string;
  n_holders: string | number;
  list_types: number[];
  sources: string[];
}

interface DbHolderRow extends QueryResultRow {
  code: string;
  report_date: string;
  list_type: number;
  list_type_label: string | null;
  rank: number;
  holder_id: string | null;
  holder_name: string;
  holder_nature: string | null;
  holder_type: number | null;
  holder_type_label: string | null;
  sub_type: number | null;
  holder_sub_type_label: string | null;
  is_self: boolean;
  hold_shares: string | number | null;
  hold_ratio_pct: string | number | null;
  source: string;
}

/** GET /api/sec-holders/reports?code=600000 — the report dates carrying
 *  holder rows for one security (the page's date switcher feed). */
export async function getHolderReports(
  codeParam: string,
): Promise<HolderReportsResponse> {
  const { sql } = renderSqlView("data_viz/api/services/sec-holders/holder_reports", {
    code_pred: sqlFrag("code = ANY($1::text[])"),
  });
  const rows = await queryRows<DbHolderReportRow>(sql, [holderCodeVariants(codeParam)]);
  return {
    code: codeParam,
    reports: rows.map((r) => ({
      report_date: r.report_date,
      n_holders: Number(r.n_holders),
      list_types: (r.list_types ?? []).map(Number),
      sources: r.sources ?? [],
    })),
  };
}

/** GET /api/sec-holders?code=600000[&date=2026-06-30] — the holder rows
 *  for one security's latest (or given) report date, grouped by list. */
export async function getHolders(
  codeParam: string,
  dateParam?: string,
): Promise<HoldersResponse> {
  const variants = holderCodeVariants(codeParam);
  const date = dateParam?.trim();

  const { sql } = renderSqlView("data_viz/api/services/sec-holders/holder_rows", {
    code_pred: sqlFrag("code = ANY($1::text[])"),
    date_pred: sqlFrag(
      date
        ? "report_date = $2::date"
        : "report_date = (SELECT MAX(report_date) FROM stats.sec_holder_positions WHERE code = ANY($1::text[]))",
    ),
    list_type_decode: sqlFrag(labelDecodeSql("holder_list_type", "list_type")),
    holder_type_decode: sqlFrag(labelDecodeSql("sec_owner_type", "holder_type")),
    holder_sub_type_decode: sqlFrag(labelDecodeSql("sec_owner_sub_type", "sub_type")),
  });
  const params = date ? [variants, date] : [variants];
  const rows = await queryRows<DbHolderRow>(sql, params);

  const latest = rows[0]?.report_date ?? date ?? null;
  const byList = new Map<number, DbHolderRow[]>();
  for (const r of rows) {
    if (latest && r.report_date !== latest) continue;
    const list = byList.get(r.list_type) ?? [];
    list.push(r);
    byList.set(r.list_type, list);
  }

  const groups: HolderListGroup[] = [...byList.entries()]
    .sort(([a], [b]) => a - b)
    .map(([listType, listRows]) => ({
      list_type: listType,
      list_type_label: listRows[0]?.list_type_label ?? null,
      rows: listRows.map(toHolderPayload),
    }));

  return {
    code: codeParam,
    report_date: latest,
    groups,
  };
}

function toHolderPayload(r: DbHolderRow): HolderRowPayload {
  return {
    rank: Number(r.rank),
    holder_name: r.holder_name,
    holder_nature: r.holder_nature,
    holder_type: r.holder_type ?? null,
    holder_type_label: r.holder_type_label,
    holder_sub_type: r.sub_type ?? null,
    holder_sub_type_label: r.holder_sub_type_label,
    holder_id: r.holder_id,
    is_self: Boolean(r.is_self),
    hold_shares: r.hold_shares == null ? null : Number(r.hold_shares),
    hold_ratio_pct: r.hold_ratio_pct == null ? null : Number(r.hold_ratio_pct),
    source: r.source,
  };
}

// ----------------------------------------------------------------------------
// Holder ENTITY (the Entity page) — the registry seen from the holder.
// ----------------------------------------------------------------------------

/** `min_securities` of the entity tree: an entity must hold positions in
 *  at least this many securities to be listed (the page's "holds ≥ N"
 *  filter; 1 = every entity with a position). */
export const HOLDER_ENTITY_MIN_SECURITIES = 1;
export const HOLDER_ENTITY_MAX_SECURITIES = 100;

/** The security types an entity's positions can be scoped to — the Entity
 *  page's All | Stock | ETF filter (`sec_type` on both entity routes);
 *  null / absent = stocks and ETFs. The scope narrows BOTH the tree (an
 *  entity's "N held" counts that type alone) and the entity's positions. */
export type HolderEntityScope = "etf" | "stock" | null;

/** How many calendar days back from a report date a close may lie to price
 *  a position. Report dates are period ends — often a weekend or holiday —
 *  and the measured gap is 0-2 days; no close inside the window leaves the
 *  position UNPRICED rather than reaching for an older price (most ETFs'
 *  price history only starts 2026-07-31). */
export const ENTITY_POSITION_PRICE_LOOKBACK_DAYS = 14;

/** The page's `sec_type` label → the positions table's own label_dim
 *  'sec_type' code (never a literal in the view). */
function positionSecType(scope: HolderEntityScope): number | null {
  return scope == null ? null : (LABEL_CODE.sec_type[scope] ?? null);
}

/** A NUMERIC column as a JS number (pg returns numerics as strings). */
function toNumber(v: string | number | null | undefined): number | null {
  return v == null ? null : Number(v);
}

interface DbHolderEntityRow extends QueryResultRow {
  holder_id: string;
  holder_name: string;
  holder_type: number | null;
  holder_type_label: string | null;
  sub_type: number | null;
  holder_sub_type_label: string | null;
  n_securities: string | number;
  n_positions: string | number;
}

interface DbHolderEntityPositionRow extends DbHolderEntityRow {
  report_date: string;
  code: string;
  name: string | null;
  sec_type: "etf" | "stock" | null;
  list_type: number;
  full_list_present: boolean;
  n_rows: string | number;
  hold_shares: string | number | null;
  hold_ratio_pct: string | number | null;
  price_date: string | null;
  price: string | number | null;
  hold_value_cny: string | number | null;
}

/** The entity tree's two decode fragments (shared by its two queries). */
function holderEntityDecodes() {
  return {
    holder_type_decode: sqlFrag(labelDecodeSql("sec_owner_type", "h.type")),
    holder_sub_type_decode: sqlFrag(labelDecodeSql("sec_owner_sub_type", "h.sub_type")),
  };
}

/** GET /api/sec-holders/entity-tree?min_securities=N[&sec_type=etf|stock] —
 *  the holder entities' classification tree for the Entity page's nav: L1
 *  holder type → L2 holder sub type (the type itself when the entity is not
 *  refined) → the entities as items, the most securities held first. An
 *  item's code is the holder id (the entity's name as the registry keys
 *  it) and its name the number of securities it holds ("<n> held") — of the
 *  scope's security type when `scope` narrows it. Industry-primary: the
 *  tree has no strategy column and no exchange scope. */
export async function getHolderEntityTree(
  minSecurities: number,
  scope: HolderEntityScope = null,
): Promise<SectorNode[]> {
  const rows = await querySqlView<DbHolderEntityRow>(
    "data_viz/api/services/sec-holders/entity_tree",
    {
      min_securities: minSecurities,
      position_sec_type: positionSecType(scope),
      ...holderEntityDecodes(),
    },
  );
  // sector id → its node under construction (industries keyed by slug)
  const sectors = new Map<string, {
    sector_label: string;
    industries: Map<string, { industry_label: string; items: Array<{ code: string; name: string }> }>;
  }>();
  for (const r of rows) {
    const sectorId = r.holder_type_label ?? `type_${r.holder_type ?? "null"}`;
    // the un-refined entities sit in a node named after their own type
    const industrySlug = r.holder_sub_type_label ?? sectorId;
    let sector = sectors.get(sectorId);
    if (!sector) {
      sector = { sector_label: sectorId, industries: new Map() };
      sectors.set(sectorId, sector);
    }
    let industry = sector.industries.get(industrySlug);
    if (!industry) {
      industry = { industry_label: industrySlug, items: [] };
      sector.industries.set(industrySlug, industry);
    }
    const n = Number(r.n_securities);
    industry.items.push({ code: r.holder_id, name: `${n} held` });
  }
  return Array.from(sectors, ([sector_id, sector]) => {
    // the type's own (un-refined) node first, then its refinements
    const industries = Array.from(sector.industries, ([industry_slug, ind]) => ({
      industry_id: industry_slug,
      industry_label: ind.industry_label,
      industry_slug,
      count: ind.items.length,
      items: ind.items,
    })).sort((a, b) => Number(b.industry_slug === sector_id)
      - Number(a.industry_slug === sector_id));
    return {
      sector_id,
      sector_label: sector.sector_label,
      count: industries.reduce((n, ind) => n + ind.count, 0),
      industries,
    };
  });
}

/** GET /api/sec-holders/entity?holder_id=…[&sec_type=etf|stock] — one
 *  holder entity's positions: the security × report-date rows it discloses
 *  (each the SUM of the holder's rows on its primary list for that report —
 *  the full-list row over the float-list twin of the same position), with
 *  the holding count, the report-date close and their product; its registry
 *  header on the payload. `scope` narrows the positions to one security
 *  type. Null when the id has no position row. */
export async function getHolderEntity(
  holderId: string,
  scope: HolderEntityScope = null,
): Promise<HolderEntityResponse | null> {
  const rows = await querySqlView<DbHolderEntityPositionRow>(
    "data_viz/api/services/sec-holders/entity_positions",
    {
      holder_id: holderId,
      position_sec_type: positionSecType(scope),
      sec_type_etf: LABEL_CODE.sec_type.etf,
      sec_type_stock: LABEL_CODE.sec_type.stock,
      px_lookback_days: ENTITY_POSITION_PRICE_LOOKBACK_DAYS,
      ...holderEntityDecodes(),
    },
  );
  if (rows.length === 0) return null;
  const head = rows[0];
  const positions: HolderEntityPosition[] = rows.map((r) => ({
    report_date: r.report_date,
    code: r.code,
    name: r.name,
    sec_type: r.sec_type,
    list_type: Number(r.list_type),
    full_list_present: r.full_list_present === true,
    n_rows: Number(r.n_rows),
    hold_shares: toNumber(r.hold_shares),
    hold_ratio_pct: toNumber(r.hold_ratio_pct),
    price: toNumber(r.price),
    price_date: r.price_date,
    hold_value_cny: toNumber(r.hold_value_cny),
  }));
  return {
    holder_id: head.holder_id,
    holder_name: head.holder_name,
    holder_type: head.holder_type ?? null,
    holder_type_label: head.holder_type_label,
    holder_sub_type: head.sub_type ?? null,
    holder_sub_type_label: head.holder_sub_type_label,
    n_securities: new Set(rows.map((r) => r.code)).size,
    report_dates: Array.from(new Set(rows.map((r) => r.report_date))).sort(),
    positions,
  };
}
