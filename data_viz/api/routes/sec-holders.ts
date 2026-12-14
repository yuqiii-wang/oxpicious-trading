/**
 * Sec Holders API routes.
 */
import { Router, type Request, type Response } from "express";
import {
  wrapAsync,
  strParam,
  dateParam,
  intParam,
  enumParam,
  HttpError,
} from "../lib/http.js";
import {
  getHolderReports,
  getHolders,
  getHolderEntityTree,
  getHolderEntity,
  HOLDER_ENTITY_MIN_SECURITIES,
  HOLDER_ENTITY_MAX_SECURITIES,
  type HolderEntityScope,
} from "../services/sec/sec-holders.service.js";

const router = Router();

/** The entity routes' security-type scope (the Entity page's All | Stock |
 *  ETF filter): absent = stocks and ETFs; anything else → 400. */
const ENTITY_SCOPE_VALUES = ["etf", "stock"] as const;

function entityScopeParam(req: Request): HolderEntityScope {
  return enumParam(req, "sec_type", ENTITY_SCOPE_VALUES, { strict: true }) ?? null;
}

/** GET /api/sec-holders?code=600000[&date=2026-06-30]
 *  The holder rows for one security's latest (or given) report date,
 *  grouped by list (shareholder_full / shareholder_float / fund_holder). */
router.get("/", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  const date = dateParam(req, "date", { strict: true });
  res.json(await getHolders(code, date));
}));

/** GET /api/sec-holders/reports?code=600000
 *  The report dates that carry holder rows for the security (the page's
 *  date switcher feed). */
router.get("/reports", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  res.json(await getHolderReports(code));
}));

/** GET /api/sec-holders/entity-tree[?min_securities=N][&sec_type=etf|stock]
 *  The holder entities' classification tree for the Entity page's nav
 *  (SectorNode[]): L1 holder type → L2 holder sub type (the type itself
 *  when the entity is not refined) → the entities as items (code = holder
 *  id, name = "<n> held"), the most securities held first. `min_securities`
 *  lists only the entities holding positions in at least N securities;
 *  `sec_type` counts (and admits by) that security type alone. */
router.get("/entity-tree", wrapAsync(async (req: Request, res: Response) => {
  const minSecurities = intParam(req, "min_securities", {
    default: HOLDER_ENTITY_MIN_SECURITIES,
    strict: true,
    min: HOLDER_ENTITY_MIN_SECURITIES,
    max: HOLDER_ENTITY_MAX_SECURITIES,
  }) ?? HOLDER_ENTITY_MIN_SECURITIES;
  res.json(await getHolderEntityTree(minSecurities, entityScopeParam(req)));
}));

/** GET /api/sec-holders/entity?holder_id=<name>[&sec_type=etf|stock]
 *  One holder entity's positions across securities over the report dates
 *  (the Entity page's stacked bars): holding count, the report-date close
 *  and their product per (security, report date). `sec_type` narrows the
 *  positions to that security type. 404 when the id has no position in the
 *  scope. */
router.get("/entity", wrapAsync(async (req: Request, res: Response) => {
  const holderId = strParam(req, "holder_id", { required: true });
  const scope = entityScopeParam(req);
  const entity = await getHolderEntity(holderId, scope);
  if (entity === null) {
    throw HttpError.notFound(
      `Holder entity '${holderId}' has no position row in stats.sec_holder_positions`
      + (scope ? ` for sec_type=${scope}` : ""),
    );
  }
  res.json(entity);
}));

export default router;
