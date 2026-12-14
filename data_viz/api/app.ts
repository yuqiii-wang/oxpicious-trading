/**
 * Express API server for the data_viz dashboard.
 * Queries the PostgreSQL database (stats schema) via the shared db service.
 * See services/db.service.ts for connection-pool setup and database/.env for config.
 */
import express, {
  type Request,
  type Response,
  type NextFunction,
} from "express";
import cors from "cors";
// gzip responses — the MA-Spread chart JSON alone is ~64 MB uncompressed;
// compression cuts the transfer through the vite proxy chain by ~5-10x.
// Level 1 over level 6 (default): the big payloads (MA-Spread, CFFEX
// options combined ~170MB) are served over localhost where bandwidth is
// free but CPU is not — level 1 halves the gzip CPU for ~30% larger
// bodies that the loopback absorbs instantly.
import compression from "compression";

import { sendError, sendThrowable } from "./lib/http.js";
import { recordCaution } from "./services/caution-log.service.js";
import debtRoutes from "./routes/debt.js";
import macroRoutes from "./routes/macro.js";
import usMacroRoutes from "./routes/usmacro.js";
import pbocRoutes from "./routes/pboc.js";
import optionsRoutes from "./routes/options.js";
import etfMarginRoutes from "./routes/etf-margin.js";
import indexRoutes from "./routes/index.js";
import secCompositionRoutes from "./routes/sec-composition.js";
import secHoldersRoutes from "./routes/sec-holders.js";
import secIssuersRoutes from "./routes/sec-issuers.js";
import stockRoutes from "./routes/stock.js";
import secBoardRoutes from "./routes/sec-board.js";
import { router as futuresRoutes } from "./routes/futures.js";
import liveDataRoutes from "./routes/live-data/index.js";
import liveOptionsRoutes from "./routes/live-options.js";
import analysisRoutes from "./routes/analysis/index.js";
import analysisInsightsRoutes from "./routes/analysis-insights.js";
import textRoutes from "./routes/text/index.js";
import secBaselineRoutes from "./routes/sec-baseline.js";
import strategyRoutes from "./routes/strategy.js";
import newsRoutes from "./routes/news.js";
import aiRoutes from "./routes/ai/index.js";
import aiThreadRoutes from "./routes/ai-threads.js";
import cacheRoutes from "./routes/cache.js";
import monitorRoutes from "./routes/monitor/index.js";
import configRoutes from "./routes/config/index.js";
import docsRoutes from "./routes/docs.js";

const app: express.Application = express();

app.use(cors());
app.use(compression({ level: 1 }));
app.use(express.json({ limit: "10mb" }));
app.use(express.urlencoded({ extended: true, limit: "10mb" }));

/**
 * API Routes
 */
app.use("/api/debt", debtRoutes);
app.use("/api/macro", macroRoutes);
app.use("/api/usmacro", usMacroRoutes);
app.use("/api/pboc", pbocRoutes);
app.use("/api/szse-options", optionsRoutes);
app.use("/api/etf-margin", etfMarginRoutes);
app.use("/api/index", indexRoutes);
app.use("/api/sec-composition", secCompositionRoutes);
app.use("/api/sec-holders", secHoldersRoutes);
app.use("/api/sec-issuers", secIssuersRoutes);
app.use("/api/sec-board", secBoardRoutes);
app.use("/api/stock", stockRoutes);
app.use("/api/futures", futuresRoutes);
app.use("/api/live-data", liveDataRoutes);
app.use("/api/live-options", liveOptionsRoutes);
app.use("/api/analysis", analysisRoutes);
app.use("/api/analysis-insights", analysisInsightsRoutes);
app.use("/api/text", textRoutes);
app.use("/api/sec-baseline", secBaselineRoutes);
app.use("/api/strategy", strategyRoutes);
app.use("/api/news", newsRoutes);
app.use("/api/ai", aiRoutes);
app.use("/api/ai", aiThreadRoutes);
app.use("/api/cache", cacheRoutes);
app.use("/api/monitor", monitorRoutes);
app.use("/api/config", configRoutes);
app.use("/api/docs", docsRoutes);

/**
 * Health check
 */
app.use("/api/health", (_req: Request, res: Response) => {
  res.status(200).json({ success: true, message: "ok" });
});

/**
 * Error handler — every non-2xx body is the standard ApiErrorBody
 * ({ success: false, error, code?, details? }; see lib/http.ts +
 * CONTRACTS.md). Honors HttpError and the service-layer
 * `Object.assign(new Error, { status })` convention via sendThrowable.
 */
app.use((error: Error, req: Request, res: Response, _next: NextFunction) => {
  // Express identifies an error middleware by 4-arg arity — `_next` is
  // required in the signature even though every error is answered here.
  void _next;
  console.error("[api] unhandled error:", error);
  // UNEXPECTED API errors are cautions too (monitor.caution_log, the
  // Cautions tab): console.error dies with the process; the row stays
  // queryable. Client errors (HttpError 4xx / the `{status}` convention
  // — a bad param, a missing row) are the API working correctly and are
  // NOT cautions; 5xx and statusless throws are. Deduped per
  // method+path+error class — a failing endpoint bumps its one open row
  // instead of flooding the table. recordCaution is never-throw, so
  // this cannot loop on a DB outage.
  const status = (error as Error & { status?: number }).status;
  if (status == null || status >= 500) {
    void recordCaution({
      service: "data_viz.api",
      source: "service",
      severity: "error",
      title: `API ${req.method} ${req.path} failed: ${error.name}: ${error.message}`,
      dedupeKey: `${req.method}:${req.path}:${error.name}`,
      detail: {
        method: req.method,
        path: req.path,
        query: req.query as Record<string, unknown>,
        error: `${error.name}: ${error.message}`,
      },
    });
  }
  sendThrowable(res, error);
});

/**
 * 404 handler
 */
app.use((_req: Request, res: Response) => {
  sendError(res, 404, "API not found");
});

export default app;
