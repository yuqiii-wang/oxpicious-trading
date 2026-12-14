/**
 * Sec Issuers API routes.
 */
import { Router, type Request, type Response } from "express";
import { wrapAsync, strParam } from "../lib/http.js";
import { getIssuer } from "../services/sec/sec-issuers.service.js";

const router = Router();

/** GET /api/sec-issuers?code=510300 — the security's ISSUER
 *  (ETF fund manager / stock listed company; null for indices and
 *  securities with no curated issuer row). */
router.get("/", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  res.json(await getIssuer(code));
}));

export default router;
