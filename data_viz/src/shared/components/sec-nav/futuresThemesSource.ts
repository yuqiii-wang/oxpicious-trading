/**
 * futuresThemesSource — shared SecNavThemesSource for the `futures` scope.
 *
 * Futures have a 2-axis setup: venue (ALL / CFFEX / HKEX / SGX) × contract
 * type (INDEX 股指期货 / BOND 国债期货) → product chips (IF, IC, IH, IM, CN,
 * MCA, T, TF, TL, TS). There is no Strategy column and no L2 sub-industry;
 * wrapping each contract type as one SectorNode with a single synthetic
 * IndustryNode lets useSecNav, SecClassificationNav's `futures` tree shape,
 * CodeSearchBar, and findItemName work unchanged.
 */
import type { FuturesProduct, SectorNode } from "@shared/types";
import {
  fetchFuturesProducts,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { FuturesVenue } from "@/shared/components/sec-classification/navScope";
import type { SecNavThemesSource } from "./types";

/** Derive the listing venue from the futures product prefix (matching
 *  stats.futures_identity: CN = SGX, MCA = HKEX, CFFEX = IC/IF/IH/IM/T/TF/TL/TS). */
export function venueForFuturesProduct(productCode: string): Exclude<FuturesVenue, "ALL"> {
  const code = productCode.toUpperCase();
  if (code === "CN") return "SGX";
  if (code === "MCA") return "HKEX";
  return "CFFEX";
}

function normalizeVenue(exchange: string | null): FuturesVenue {
  const ex = (exchange ?? "").toUpperCase();
  if (ex === "CFFEX" || ex === "HKEX" || ex === "SGX") return ex;
  return "ALL";
}

/** Display order inside each contract type (most liquid onshore benchmarks
 *  first, offshore A50 after; bond futures ordered by flagship 10Y then tenor). */
const PRODUCT_ORDER: Record<string, number> = {
  IF: 0,
  IC: 1,
  IH: 2,
  IM: 3,
  CN: 4,
  MCA: 5,
  T: 0,
  TF: 1,
  TS: 2,
  TL: 3,
};

function sortProducts(list: FuturesProduct[]): FuturesProduct[] {
  return [...list].sort((a, b) => {
    const oa = PRODUCT_ORDER[a.product_code] ?? 99;
    const ob = PRODUCT_ORDER[b.product_code] ?? 99;
    if (oa !== ob) return oa - ob;
    return a.product_code.localeCompare(b.product_code);
  });
}

export function createFuturesThemesSource(): SecNavThemesSource {
  return {
    themes: async (exchange: string | null): Promise<SectorNode[]> => {
      const venue = normalizeVenue(exchange);
      const { products } = await fetchFuturesProducts();
      // Guard against duplicate product_code rows (defensive alongside DISTINCT ON).
      const byCode = new Map<string, FuturesProduct>();
      for (const p of products) {
        if (!byCode.has(p.product_code)) byCode.set(p.product_code, p);
      }
      const filtered = Array.from(byCode.values()).filter(
        (p) => venue === "ALL" || venueForFuturesProduct(p.product_code) === venue,
      );

      const indexProducts = sortProducts(
        filtered.filter((p) => p.contract_type === "index"),
      );
      const bondProducts = sortProducts(
        filtered.filter((p) => p.contract_type === "bond"),
      );

      const sectors: SectorNode[] = [];
      if (indexProducts.length > 0) {
        const items = indexProducts.map((p) => ({
          code: p.product_code,
          name: p.name,
        }));
        sectors.push({
          sector_id: "INDEX",
          sector_label: "股指期货",
          count: items.length,
          industries: [
            {
              industry_id: "INDEX",
              industry_label: "股指期货",
              industry_slug: "index",
              count: items.length,
              items,
            },
          ],
        });
      }
      if (bondProducts.length > 0) {
        const items = bondProducts.map((p) => ({
          code: p.product_code,
          name: p.name,
        }));
        sectors.push({
          sector_id: "BOND",
          sector_label: "国债期货",
          count: items.length,
          industries: [
            {
              industry_id: "BOND",
              industry_label: "国债期货",
              industry_slug: "bond",
              count: items.length,
              items,
            },
          ],
        });
      }
      return sectors;
    },
    strategyThemes: async () => [],
    invalidate: () => invalidateCacheForPrefix("/api/futures/products"),
  };
}
