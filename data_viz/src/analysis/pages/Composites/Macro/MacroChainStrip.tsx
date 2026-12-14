/**
 * MacroChainStrip — the four links of ONE index's TRANSMISSION CHAIN
 * (外盘传导链) as a strip of tiles at the top of the per-index card:
 * OPEN (the US night → the open gap), SESSION (the gap → the open→close
 * move), CLOSE (the US night → the close-to-close return), NEXT DAY
 * (today's close → tomorrow). The tiles sit in ONE row — the chain is a
 * sequence, and a wrapped arrow would point at nothing — rendered by the
 * shared StepStrip (the strategy trainer's step strip uses it too).
 *
 * Every number is the chain view's stored one; the reading under the tiles
 * strings them into the impact study's finding — the night is priced at
 * the open, the session gives part of it back, a fraction survives into
 * the close, and (for 000001) nothing carries to the next day.
 */
import { Box, Typography } from "@mui/material";
import type { MacroTransmissionChain } from "@shared/types";
import StepStrip, { type StepTile } from "@/shared/components/step-strip/StepStrip";
import { fmtCorr, fmtRate, fmtSigned } from "./constants";

/** What the session does with an UP gap (the fade slope on it): a
 *  negative slope gives the gap back, a positive one adds to it — the
 *  tile's short form and the reading's phrase. */
function sessionAction(slope: number | null): { tile: string; reading: string } {
  if (slope == null) return { tile: "—", reading: "— (no slope on record)" };
  const pct = `${(Math.abs(slope) * 100).toFixed(0)}%`;
  return slope < 0
    ? { tile: `gives back ${pct}`, reading: `gives back ${pct} of an up gap` }
    : { tile: `adds ${pct}`, reading: `adds ${pct} to an up gap` };
}

/** The chain's four tiles. */
function chainTiles(chain: MacroTransmissionChain, name: string): StepTile[] {
  return [
    {
      step: "OPEN",
      link: "US night → open gap",
      headline: `corr ${fmtCorr(chain.gap_corr)}`,
      detail: [
        `a 1% S&P 500 night opens ${name} ${fmtSigned(chain.gap_beta, 3)}%`,
        `the night explains ${fmtRate(chain.gap_r2)} of the gap's variance · n ${chain.gap_n}`,
      ],
    },
    {
      step: "SESSION",
      link: "open gap → open→close",
      headline: `${sessionAction(chain.fade_slope_up_gap).tile} of an up gap`,
      detail: [
        `overnight leg ${fmtSigned(chain.mean_gap_pct)}% a day · session leg ${fmtSigned(chain.mean_intraday_pct)}%`,
        `slope on a down gap ${fmtSigned(chain.fade_slope_down_gap, 3)} · n up ${chain.fade_up_n} / down ${chain.fade_down_n}`,
      ],
    },
    {
      step: "CLOSE",
      link: "US night → close-to-close",
      headline: `corr ${fmtCorr(chain.close_corr)}`,
      detail: [
        `slope ${fmtSigned(chain.close_beta, 3)} · up nights ${fmtSigned(chain.close_beta_up_nights, 3)} vs down nights ${fmtSigned(chain.close_beta_down_nights, 3)}`,
        `explains ${fmtRate(chain.close_r2)} of the day's variance · closes up ${fmtRate(chain.up_rate_le_m2)} after a ≤ −2% night, ${fmtRate(chain.up_rate_gt_p2)} after > +2%`,
      ],
    },
    {
      step: "NEXT DAY",
      link: "today's close → tomorrow",
      headline: `corr ${fmtCorr(chain.next_close_corr)}`,
      detail: [
        `US night → next close ${fmtCorr(chain.night_next_close_corr)} · close → next open ${fmtCorr(chain.next_open_corr)}`,
        `the loop back: session → next US night ${fmtCorr(chain.cn_to_us_corr)}`,
      ],
    },
  ];
}

interface Props {
  chain: MacroTransmissionChain;
  /** The picked index's display name — the OPEN tile's subject. */
  name: string;
}

export default function MacroChainStrip({ chain, name }: Props) {
  const tiles = chainTiles(chain, name);
  const reading = `Across ${chain.n} sessions with a US night: the night is priced at the open (corr ${fmtCorr(chain.gap_corr)}), `
    + `the session ${sessionAction(chain.fade_slope_up_gap).reading}, `
    + `${fmtRate(chain.close_r2)} of the day's variance is still the night's at the close`
    + ` — and the carry of today's close into tomorrow is corr ${fmtCorr(chain.next_close_corr)}.`;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.75 }}>
      <StepStrip tiles={tiles} />
      <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.72rem" }}>
        {reading}
      </Typography>
    </Box>
  );
}
