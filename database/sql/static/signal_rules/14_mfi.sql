-- mfi — the family knowledge document (see 00_schema.sql).
-- 2026-12-07 seed: the Money Flow Index (the ma-spread money_flow step's
-- analysis.mov_ave_money_flow) as rule cells — the volume-weighted RSI.
-- Signal type 16; computable on close + turnover sources.
INSERT INTO static.signal_rules_docs (signal_type, document, updated_at)
SELECT ld.code,
       $json${
  "source": "analysis.mov_ave_money_flow (the ma-spread pipeline's money_flow step), LEFT JOINed per code+sec_type+date onto the base OHLCV frame. MFI(N) = 100 * P / (P + Ng), P / Ng the window's TURNOVER on the days the typical price rose / fell (Quong & Soudack 1989 — the volume-weighted RSI; ties count to neither, simple sums; turnover IS the money traded, so the flow is the signed turnover itself). Volume = trading_amount (成交额). The response measured is the code's own forward blend (the trade is the security, the MFI columns are the trigger); the bars are per-code adaptive trailing-5y quantiles (the 2026-12-15 lookback cap); the family's universe is the requested codes whose money-flow rows carry turnover",
  "sub_signals": {
    "mfi14_1pct": {
      "meaning": "MFI(14) falls below the code's OWN bottom 1% tail quantile over its trailing 5y — the money-flow capitulation (the deepest claim; nested carving: a deeper breach never double-counts at a shallower tail). BUY below the bottom tail / SELL above the mirrored top tail (exit timing)",
      "trigger": "BUY: mfi_14 < its trailing-1260d bottom-1% adaptive quantile (shifted one row), not claimed by a deeper tail; SELL: mfi_14 > the top-1% quantile, not claimed deeper"
    },
    "mfi14_2pct": {
      "meaning": "The same two populations at the wider 2% tail (claims what the 1% tail has not)",
      "trigger": "BUY: mfi_14 < bottom-2% quantile (not the 1%); SELL: mfi_14 > top-2% quantile (not the 1%)"
    },
    "mfi14_3pct": {
      "meaning": "The same two populations at the 3% tail",
      "trigger": "BUY: mfi_14 < bottom-3% quantile (not 1%/2%); SELL: mfi_14 > top-3% quantile (not 1%/2%)"
    },
    "mfi14_5pct": {
      "meaning": "The same two populations at the family's widest 5% tail",
      "trigger": "BUY: mfi_14 < bottom-5% quantile (not 1%/2%/3%); SELL: mfi_14 > top-5% quantile (not 1%/2%/3%)"
    },
    "mfi10_1pct": {
      "meaning": "The 10-row MFI at the 1% tail — the faster twin (the mov_rsi family's measured best buy window)",
      "trigger": "BUY: mfi_10 < its bottom-1% adaptive quantile; SELL: mfi_10 > the top-1% quantile"
    },
    "mfi10_2pct": {
      "meaning": "The 10-row MFI at the 2% tail",
      "trigger": "BUY: mfi_10 < bottom-2% quantile (not the 1%); SELL: mfi_10 > top-2% quantile (not the 1%)"
    },
    "mfi10_3pct": {
      "meaning": "The 10-row MFI at the 3% tail",
      "trigger": "BUY: mfi_10 < bottom-3% quantile (not 1%/2%); SELL: mfi_10 > top-3% quantile (not 1%/2%)"
    },
    "mfi10_5pct": {
      "meaning": "The 10-row MFI at the widest 5% tail",
      "trigger": "BUY: mfi_10 < bottom-5% quantile (not 1%/2%/3%); SELL: mfi_10 > top-5% quantile (not 1%/2%/3%)"
    },
    "mfi14_fswing": {
      "meaning": "The Wilder failure swing on MFI(14) (the RSI canon study's graduate, on the money-flow reading): inside a 5%-tail breach episode — trough, bounce high, a re-dip that HOLDS above the trough, the first cross back above the bounce high. The money flow stopped leaving at the new low. BUY only (the sell mirror unmeasured)",
      "trigger": "BUY: the pattern-completion day of a trough -> bounce -> higher re-dip -> cross above the bounce high inside an mfi_14 bottom-5%-tail breach episode. Recorded value = the trigger day's MFI, reference = the trough MFI, depth = the MFI points past the bounce high / 10"
    },
    "mfi10_fswing": {
      "meaning": "The same failure-swing pattern on MFI(10)",
      "trigger": "BUY: the pattern-completion day inside an mfi_10 bottom-5%-tail breach episode"
    },
    "mfi14_div": {
      "meaning": "The price / MFI divergence between two consecutive price swing points: BUY a price LOWER low whose MFI holds HIGHER (money no longer leaving at the new low), SELL a price HIGHER high whose MFI is LOWER (the inflow fading at the new high)",
      "trigger": "two consecutive price pivot lows (the extreme of the 3 rows on either side) at most 60 rows apart with price lower at the second and MFI higher — the trigger is the second pivot's confirmation day (3 rows after it, no look-ahead); the mirror at pivot highs for the SELL. Recorded value = the trigger day's MFI, reference = the first pivot's MFI, depth = the MFI gap / 10"
    }
  },
  "principles": {
    "money_flow": "MFI weights the RSI idea by money actually traded — a low MFI is the price low confirmed by volume flowing out, the cleaner capitulation",
    "bars": "per-code adaptive trailing-1260-row percentile quantiles, min 252 obs, SHIFTED one row (the mov_rsi convention — a fixed 20/80 either never triggers or triggers constantly)",
    "episodes": "one signal per episode, first day, delay 0; K=5 plain absorb on the code's own traded rows",
    "nested_carving": "widest-first — the deeper tail claims first, a deep breach counts once at its deepest claim (1% > 2% > 3% > 5%)",
    "asymmetry": "the SELL sides are EXIT TIMING (the equity asymmetry); the failure swing is BUY-only",
    "regime": "REGIME-FREE (pooled) + the TREND split",
    "ohlcv_needs": "turnover (the typical price is the close where the range is not published)"
  }
}$json$::jsonb,
       '2026-12-07'::timestamp
FROM static.label_dim ld
WHERE ld.domain = 'signal_type' AND ld.label = 'mfi'
ON CONFLICT (signal_type) DO UPDATE
SET document = EXCLUDED.document,
    updated_at = EXCLUDED.updated_at;
