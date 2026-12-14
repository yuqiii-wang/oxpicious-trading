/**
 * Signals Risks nav themes trees — listRiskThemes (L1 sector -> L2
 * industry -> items) and listRiskStrategyThemes (L1 strategy -> L2
 * theme -> items) over the risk-bearing universe per sec_type
 * (etf / index / stock / industry). Mirrors analysis/pe/themes.ts.
 */
import { querySqlView } from "@api/lib/sql-views";
import { matchesExchange, stripExchangeSuffix } from "@api/lib/classify-etf";
import {
  buildIndustryClassifiedThemes,
  buildIndustryStrategyThemes,
  buildStrategyThemesFromRows,
} from "@api/services/_shared";
import {
  cachedRows,
  listIndustryEntityClassRows,
} from "@api/services/infra/classification-cache.js";
import type { QueryResultRow } from "pg";
import type { IndustryNode, SectorNode, StrategyNode } from "@shared/types";
import { normalizeRiskSecType, riskSecTypeCode } from "./_key.js";

const VIEW_ROOT = "data_viz/api/services/analysis/signals/risks/themes/";

interface DbMetaRow extends QueryResultRow {
  code: string;
  name: string;
  sector_id: string;
  sector_label: string;
  industry_id: string;
  industry_label: string;
  industry_slug: string;
  is_industry_not_strategy: boolean;
  exchange: string;
}

interface DbIndustryCodeRow extends QueryResultRow {
  code: string;
  name: string;
}

async function listRiskMetaRows(
  secType: "etf" | "index" | "stock",
): Promise<DbMetaRow[]> {
  return cachedRows(`risks_meta:${secType}`, () =>
    querySqlView<DbMetaRow>(`${VIEW_ROOT}meta_rows`, {
      sec_type: riskSecTypeCode(secType),
      meta_type: secType,
    }),
  );
}

async function listRiskIndustryCodes(): Promise<DbIndustryCodeRow[]> {
  return cachedRows("risks_meta:industry", () =>
    querySqlView<DbIndustryCodeRow>(`${VIEW_ROOT}industry_codes`, {}),
  );
}

export async function listRiskThemes(
  rawSecType: string | undefined | null,
  rawExchange?: string | null,
): Promise<SectorNode[]> {
  const secType = normalizeRiskSecType(rawSecType);
  if (secType === "industry") {
    const rows = await listRiskIndustryCodes();
    const classRows = await listIndustryEntityClassRows(
      rows.map((r) => r.code),
    );
    return buildIndustryClassifiedThemes(rows, classRows);
  }
  if (secType === "exchange") {
    // the margin-exchange scope's tree is the nav's Exchange row alone
    // (the picked venue IS the entity) — no classification trees
    return [];
  }
  const exFilter = (rawExchange ?? "").trim() || null;
  const rows = await listRiskMetaRows(secType);

  const sectorMap = new Map<
    string,
    { sector_label: string; industries: Map<string, IndustryNode> }
  >();

  for (const r of rows) {
    if (!r.is_industry_not_strategy) continue;
    if (exFilter && !matchesExchange(r.exchange, exFilter)) continue;
    const code = stripExchangeSuffix(r.code);
    if (!code) continue;
    const item = { code, name: r.name ?? "" };

    if (!sectorMap.has(r.sector_id)) {
      sectorMap.set(r.sector_id, {
        sector_label: r.sector_label,
        industries: new Map(),
      });
    }
    const sector = sectorMap.get(r.sector_id)!;
    if (!sector.industries.has(r.industry_id)) {
      sector.industries.set(r.industry_id, {
        industry_id: r.industry_id,
        industry_label: r.industry_label,
        industry_slug: r.industry_slug,
        count: 0,
        items: [],
      });
    }
    const ind = sector.industries.get(r.industry_id)!;
    ind.items.push(item);
    ind.count++;
  }

  const sectors: SectorNode[] = [];
  for (const [sector_id, sector] of sectorMap) {
    const industries = Array.from(sector.industries.values()).sort((a, b) => {
      if (a.industry_id === "OTHER") return 1;
      if (b.industry_id === "OTHER") return -1;
      return b.count - a.count;
    });
    sectors.push({
      sector_id,
      sector_label: sector.sector_label,
      count: industries.reduce((sum, i) => sum + i.count, 0),
      industries,
    });
  }
  sectors.sort((a, b) => {
    if (a.sector_id === "OTHER") return 1;
    if (b.sector_id === "OTHER") return -1;
    return b.count - a.count;
  });
  return sectors;
}

export async function listRiskStrategyThemes(
  rawSecType: string | undefined | null,
  rawExchange?: string | null,
): Promise<StrategyNode[]> {
  const secType = normalizeRiskSecType(rawSecType);
  if (secType === "industry") {
    const rows = await listRiskIndustryCodes();
    const classRows = await listIndustryEntityClassRows(
      rows.map((r) => r.code),
    );
    return buildIndustryStrategyThemes(rows, classRows);
  }
  if (secType === "exchange") {
    // the margin-exchange scope's tree is the nav's Exchange row alone
    // (the picked venue IS the entity) — no strategy trees
    return [];
  }
  const exFilter = (rawExchange ?? "").trim() || null;
  const rows = await listRiskMetaRows(secType);

  const filteredRows = exFilter
    ? rows.filter((r) => matchesExchange(r.exchange, exFilter))
    : rows;

  const mappedRows = filteredRows.map((r) => ({
    code: stripExchangeSuffix(r.code),
    name: r.name,
    sector_id: r.sector_id,
    sector_label: r.sector_label,
    industry_id: r.industry_id,
    industry_label: r.industry_label,
    industry_slug: r.industry_slug,
    is_industry_not_strategy: r.is_industry_not_strategy,
  }));

  return buildStrategyThemesFromRows(mappedRows);
}
