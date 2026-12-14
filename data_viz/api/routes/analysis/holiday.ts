/**
 * Holiday / weekend study routes (/holiday/*).
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import {
  listHolidayScopes,
  getHolidayOverview,
  getHolidayProfile,
  getHolidayEvents,
  getHolidaySessions,
} from "../../services/analysis/index.js";
import { wrapAsync } from "../../lib/http.js";

const router = Router();

// ---- Holiday / weekend study (analysis.holiday_study, weekly)
//   How the A-share market trades around its closures: every closure
//   categorized weekend / short holiday (1..4 closed sessions) / long
//   holiday (5+ closed sessions, or two holiday closures bridged by
//   fewer than 5 sessions), each session's position against the next /
//   previous public-holiday event, and per (sec_type, run scope,
//   session) the cross-section's return / breadth / turnover readings
//   (analysis.holiday_events / holiday_days / holiday_study_days).
//   sec_type defaults to index, scope to all — the slices the weekly
//   run populated (index = the full universe, stock = the important
//   stocks).
//
//   GET /api/analysis/holiday/scopes
//     Returns HolidayScopesResponse: the (sec_type, scope) slices held.
//   GET /api/analysis/holiday/overview[?sec_type=&scope=]
//     Returns HolidayOverviewResponse: the latest studied session's
//     position in the holiday calendar + the next / previous holiday.
//   GET /api/analysis/holiday/profile[?sec_type=&scope=]
//     Returns HolidayProfileResponse: the closure profiles — each
//     (class, side, session-offset) bucket aggregated.
//   GET /api/analysis/holiday/events[?sec_type=&scope=]
//     Returns HolidayEventsResponse: every public-holiday event with its
//     measured five-session windows on each side.
//   GET /api/analysis/holiday/sessions[?sec_type=&scope=]
//     Returns HolidaySessionsResponse: the slice's per-session series.
router.get("/holiday/scopes", wrapAsync(async (_req: Request, res: Response) => {
  res.json(await listHolidayScopes());
}));

router.get("/holiday/overview", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getHolidayOverview(req.query.sec_type as string | undefined, req.query.scope as string | undefined));
}));

router.get("/holiday/profile", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getHolidayProfile(req.query.sec_type as string | undefined, req.query.scope as string | undefined));
}));

router.get("/holiday/events", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getHolidayEvents(req.query.sec_type as string | undefined, req.query.scope as string | undefined));
}));

router.get("/holiday/sessions", wrapAsync(async (req: Request, res: Response) => {
  res.json(await getHolidaySessions(req.query.sec_type as string | undefined, req.query.scope as string | undefined));
}));

export default router;
