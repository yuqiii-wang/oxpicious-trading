/**
 * Shared AI-Ask plumbing for the Debt pages: the static instruments and
 * the docs-backed spec builder (each page renders one semantic block
 * behind one ui.debt.* doc id).
 */
import { useMemo } from "react";
import { useDocs } from "@/shared/docs";
import type { DocsParams } from "@/shared/docs";
import type { AiAskInstrument, AiAskSpec } from "@/shared/ai-ask";

export const CGB_INSTRUMENTS: AiAskInstrument[] = [
  { code: "CGB", name: "China Treasury Bond yield curve (中债国债收益率曲线)" },
];
export const NCD_INSTRUMENTS: AiAskInstrument[] = [
  { code: "NCD", name: "1Y NCD yield curves (中债同业存单收益率曲线)" },
];
export const CN_US_INSTRUMENTS: AiAskInstrument[] = [
  { code: "CGB", name: "China Treasury Bond yield curve (中债国债收益率曲线)" },
  { code: "UST", name: "US Treasury par yield curve (美国国债收益率曲线)" },
];

/** The docs-backed AiAskSpec for one ui.debt.* doc id (series names must
 *  match the plotted ECharts series exactly — derivePlotInfo matches by
 *  name). `params` resolves the seed's {{param}} templates (the
 *  roof/floor card's window/method series names). */
export function useDebtDocSpec(
  docId: string,
  instruments?: AiAskInstrument[],
  state?: Record<string, string>,
  params?: DocsParams,
): AiAskSpec {
  const docs = useDocs();
  return useMemo(() => ({
    intro: docs.text(docId, params),
    instruments,
    series: docs.series(docId, params),
    notes: docs.notes(docId, undefined, params),
    state,
  }), [docs, docId, instruments, state, params]);
}
