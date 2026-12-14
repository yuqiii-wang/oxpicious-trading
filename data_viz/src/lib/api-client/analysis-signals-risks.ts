// ---------------------------------------------------------------------------
//  Analysis Signals — Risks page (the /analysis/signals/risks UI).
//
//  Structural twin of analysis-signals-valuation.ts: nav themes trees over
//  the margin-bearing universe + rules / curves / performance reads backed
//  by analysis_signals.{risk, risk_rules, risk_performance} (populated by
//  analysis.analysis_signals.risks).
// ---------------------------------------------------------------------------
import { fetchJson } from "./_cache";
import type {
  RiskCurvesResponse,
  RiskPerformanceResponse,
  RiskRulesResponse,
  RiskSecType,
  SectorNode,
  StrategyNode,
} from "@shared/types";

const SIGNALS_RISKS_API = "/api/analysis/signals/risks";

export function fetchRiskThemes(
  secType: RiskSecType,
  exchange?: string | null,
): Promise<SectorNode[]> {
  const params = new URLSearchParams({ sec_type: secType });
  if (exchange) params.set("exchange", exchange);
  return fetchJson<SectorNode[]>(
    `${SIGNALS_RISKS_API}/themes?${params.toString()}`,
  );
}

export function fetchRiskStrategyThemes(
  secType: RiskSecType,
  exchange?: string | null,
): Promise<StrategyNode[]> {
  const params = new URLSearchParams({ sec_type: secType });
  if (exchange) params.set("exchange", exchange);
  return fetchJson<StrategyNode[]>(
    `${SIGNALS_RISKS_API}/strategy-themes?${params.toString()}`,
  );
}

export function fetchRiskRules(
  secType: RiskSecType,
  code: string,
): Promise<RiskRulesResponse> {
  const params = new URLSearchParams({ sec_type: secType, code });
  return fetchJson<RiskRulesResponse>(
    `${SIGNALS_RISKS_API}/rules?${params.toString()}`,
  );
}

export function fetchRiskCurves(
  secType: RiskSecType,
  code: string,
  riskType: string,
): Promise<RiskCurvesResponse> {
  const params = new URLSearchParams({
    sec_type: secType,
    code,
    risk_type: riskType,
  });
  return fetchJson<RiskCurvesResponse>(
    `${SIGNALS_RISKS_API}/curves?${params.toString()}`,
  );
}

export function fetchRiskPerformance(
  secType: RiskSecType,
  code: string,
  riskType: string,
): Promise<RiskPerformanceResponse> {
  const params = new URLSearchParams({
    sec_type: secType,
    code,
    risk_type: riskType,
  });
  return fetchJson<RiskPerformanceResponse>(
    `${SIGNALS_RISKS_API}/performance?${params.toString()}`,
  );
}
