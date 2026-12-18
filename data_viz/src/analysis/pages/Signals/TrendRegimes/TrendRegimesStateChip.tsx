/**
 * TrendRegimesStateChip — a day STATE chip of the Trends & Regimes page: one chip
 * grammar for every day-context vocabulary. It IS the shared TrendChip
 * (outlined, tinted, shade-graded — extended with the `accent` prop for
 * the states outside the trend vocabulary): a trend state keeps the chip's
 * own theme palette slot; a regime / alignment state rides its accent
 * (trendRegimesMeta.stateAccent). A NULL state (the alignment's insufficient
 * MA history) renders the muted unclassified word.
 */
import type { ReactNode } from "react";
import { TrendChip } from "@/shared/components/signal-code-trend/cellContext";
import { stateAccent } from "./trendRegimesMeta";

interface Props {
  /** The state vocabulary's static.label_dim domain (the rule document's
   *  underlying.label_domain). */
  labelDomain: string | null | undefined;
  /** The state's label word; null = the underlying's NULL state. */
  state: string | null;
  /** The NULL state's word (default "—"). */
  nullWord?: string;
}

export default function TrendRegimesStateChip({
  labelDomain,
  state,
  nullWord = "—",
}: Props): ReactNode {
  if (state == null) return <TrendChip trend={nullWord} />;
  const accent = stateAccent(labelDomain, state);
  return accent === undefined
    ? <TrendChip trend={state} />
    : <TrendChip trend={state} accent={accent} shadeAlpha={0.14} />;
}
