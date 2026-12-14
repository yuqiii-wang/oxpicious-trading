/**
 * Macro analytics routes (/macro/*) — the Composites "Macro" card
 * (/analysis/composites/macro). Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  getMacroOvernightPassthrough,
  getMacroOvernightBuckets,
  getMacroMarketRegime,
  getMacroMarketDaily,
  getMacroPolicyEvents,
  getMacroTransmissionChain,
  getMacroChannelExposure,
  getMacroStateDependence,
  getMacroCrossSection,
  getMacroMarketBreadth,
} from "../../services/analysis/index.js";
import { strParam, wrapAsync, HttpError } from "../../lib/http.js";

const router = Router();

router.get("/macro/overnight-passthrough", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMacroOvernightPassthrough(code));
}));

router.get("/macro/overnight-buckets", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMacroOvernightBuckets(code));
}));

router.get("/macro/transmission-chain", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMacroTransmissionChain(code));
}));

router.get("/macro/channel-exposure", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMacroChannelExposure(code));
}));

router.get("/macro/state-dependence", wrapAsync(async (req: Request, res: Response) => {
  const code = strParam(req, "code", { required: true });
  if (!code) throw HttpError.missingParam("code");
  res.json(await getMacroStateDependence(code));
}));

router.get("/macro/market-regime", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getMacroMarketRegime());
}));

router.get("/macro/market-daily", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getMacroMarketDaily());
}));

router.get("/macro/cross-section", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getMacroCrossSection());
}));

router.get("/macro/market-breadth", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getMacroMarketBreadth());
}));

router.get("/macro/policy-events", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await getMacroPolicyEvents());
}));

export default router;
