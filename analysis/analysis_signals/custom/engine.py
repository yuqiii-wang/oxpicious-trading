"""The CUSTOM rules tier's engine (analysis.analysis_signals.custom.
engine, 2026-12-10) — four rules, FIRED AS DEFINED: open_close_gap
(sub_type 6600), ema6_slope_gap (sub_type 6601, 2026-12-11 as
ma5_slope_gap; EMA6 + rename 2026-12-12), ema6_slope_deacceleration
(sub_type 6603, 2026-12-12 as the SELL-ONLY ema6_slope_drop; the turn
sub rule ema6_slope_turn 6602 REMOVED 2026-12-12, user-directed, and the
drop rule renamed + given the BUY mirror the same day — the
deacceleration rule, two-sided) and no_jump (sub_type 6604, 2026-12-13
— the tier's NO-ACTION rule: both sides of a jump day at negative
confidence; since the same day's prior-knowledge study it is the
direction-neutral REMAINDER of five one-sided no-action sub signal
rules, 6605..6609 — "THE NO-ACTION RULES" below).

COMPUTE LAYOUT (cudf-dtypes): everything except the open_close_gap
stretch walk-back is whole-frame grouped compute on the GPU (body /
gap / sigma / ema6 slope / run-lengths via ``grouped_rolling_agg`` /
``grouped_shift`` / grouped cumsum-cummax, the semantics-day masks as
elementwise bool chains, the episode ids as grouped cumsums). THE ONE
SANCTIONED HOST-NUMPY BOUNDARY PER RULE: open_close_gap's stretch
walk-back (a data-dependent backward scan — for each trigger day,
extend the qualifying window backward until the >=60% share first
fails — with no cuDF formulation; a bounded row x window 2D grid per
code (row x day grids are the approved host pattern)); the two ema6
rules' event materializations (a flat positional gather of the fired
rows — positional gathers are the approved host pattern); the
no-action rules' ONE shared pass (``JumpDayState``: a flat positional
gather of each rule's fired rows and the per-code near-extreme counts
/ evidence digests — a gather / index algorithm over the code blocks).
All unwrap
ONCE via ``host_array`` at entry and materialize through the REAL
DataFrame constructor at exit. The per-code python loop is over a
structural iterable (the code groups), never over rows.

THE EMA6 IS READ, NEVER RECOMPUTED (2026-12-12, user-directed "there
is existing EMA6 in analysis so do not duplicate calculation"): the
fetch LEFT JOINs stats.{sec_type}_tech_stats.ema6 (the builds'
precomputed span-6 recursive EMA, the macd family's value-source
precedent) onto the frame; the engine only shifts and signs it. A
join miss (a base row newer than the last tech_stats build) carries
NULL — the NULL slope breaks every run, so no trigger invents there.

SHARED FRAME PREP (``prepare_gap_frame``): both rules read the same
gap machinery — the code's own trend classification
(``analysis.trends.attach_trend``), the two σ gauges (body
|close - open| and close-to-close |close - prev_close|, each the
trailing GAP_STD_WINDOW-row std of its own magnitudes, SHIFTED one row
— no look-ahead), the day's gap READING (the LARGER of the two — one
predicate serves every clause: "> x" = either gauge beyond, "< x" =
both quiet) and the informational forward blend (the signal tier's
fixed weights over 0/3/5/10/20d; the 0-day term is 0 by definition)
with its ``blend_ok`` full-20d-realized flag. The rules' semantics
columns are rule-specific and ride on top of the prepared frame.

RULE 1 — open_close_gap (config.py carries the constants; the
semantics mirror the user-directed definition verbatim, v3
2026-12-10):
  quiet day = gap_day < GAP_BAR (the trigger — both gauges quiet);
  down day  = a DOWN move beyond GAP_BAR on either gauge
              ((open - close) > GAP_BAR * sigma_body
               OR (prev_close - close) > GAP_BAR * sigma_close);
  up day    = the mirror;
  displacement day = gap_day > DISPLACEMENT_BAR (either gauge,
              direction-neutral); big day = gap_day >
              DISPLACEMENT_ALT_BAR;
  BUY on T  = quiet[T] AND the stretch [cutoff, T] (>= STRETCH_MIN_DAYS
              traded rows, DOWN-day share >= STRETCH_MAJORITY) maximally
              extended backward — the cutoff is the stretch's FIRST day
              (capped at STRETCH_MAX_DAYS) — AND the stretch CONTAINS a
              displacement (>= 1 displacement day OR >=
              DISPLACEMENT_ALT_DAYS big days);
  SELL      = the exact mirror on the up-stretch.
One signal per stretch episode: the first quiet day inside a run of
consecutive qualifying days fires; the episode re-arms only after the
stretch condition resets (a day whose 5-day minimum fails or whose
stretch holds no displacement).

RULE 2 — ema6_slope_gap (2026-12-11 as ma5_slope_gap, user-directed
"add in analysis signals simple rules for gap, that if prev stretch 5d
or more see consistent ma5 slope >0 on narrow gap < 0.4 std trigger
sell, on slope <0 trigger buy"; EMA6 + rename 2026-12-12):
  EMA6      = the PRECOMPUTED stats.*_tech_stats.ema6 (span 6, the
              recursive EMA — recent days exponentially weighted; read
              by the fetch, NULL on a join miss and every NULL slope
              breaks the runs); slope = EMA6 vs its prior-row value
              (one day per reading);
  run       = the consecutive same-sign-slope days ENDING at each row
              (a grouped cummax of the last breaking position — the
              run length, 0 at a breaking row; sign-strictly: slope ==
              0 breaks BOTH runs);
  stretch   = the PREV stretch — the run shifted one row: the >=
              EMA6_SLOPE_STRETCH_DAYS (5) consecutive daily slope
              readings of consistent sign ending the day BEFORE the
              trigger (the trigger day's own slope is free — "prev
              stretch");
  narrow    = the trigger day's gap reading < EMA6_GAP_BAR (0.4σ, both
              gauges quiet — the shared gap gauge);
  SELL on T = a narrow-gap day inside a rising-EMA6 stretch (slope > 0
              consistently for the >= 5-day prev stretch) — exit
              timing;
  BUY on T  = the falling-EMA6 mirror (slope < 0) — the reversal side.
One fire per stretch episode: the first narrow-gap day inside each run
of consecutive qualifying (stretch) days — the open_close_gap episode
convention. The events carry the stretch's first day (cutoff_date),
its length (stretch_days) and side_share 1.0 (consistent by
construction).

RULE 3 — ema6_slope_deacceleration (sub_type 6603, 2026-12-12 as the
SELL-ONLY ema6_slope_drop, user-directed "write a sell-only rule EMA6
Slope Drop, if for 5d or more EMA6 slope is continuing rising, on day
gap > 1.0 std defined as (open close or t and t-1 close), trigger a
sell signal"; the slope precondition UPDATED the same day, user-
directed "update in EMA6 Slope Drop, slope at least two days be higher
than average to trigger sells" — the >= 5-day consistent-rising run
became the ABOVE-AVERAGE run; RENAMED + TWO-SIDED 2026-12-12,
user-directed "rename EMA6 Slope Drop to EMA6 Slope Deacceleration,
then mirror Sell ... to implement for Buy as well" — the turn sub rule
6602 removed the same day): the SAME shared EMA6 machinery and the
SAME shared gap gauge, a different TRIGGER — the BIG-gap day on the
stretch whose slope is DEACCELERATING (its own rate of climb/fall
rolling over):
  SELL on T = prev_run_a[T] >= EMA6_DEACC_AVG_STRETCH_DAYS (the last
              >= 2 CONSECUTIVE traded days whose EMA6 slope was
              HIGHER than its own trailing EMA6_DEACC_AVG_WINDOW-row
              average — the mean of the PRIOR window's slopes, min
              EMA6_DEACC_AVG_MIN_PERIODS, SHIFTED one row: the day's
              own slope never enters its own average, the σ-gauge
              convention — ending the day BEFORE the trigger; the
              trigger day's own slope is free, the "prev stretch"
              convention) AND
              gap_sig[T] > EMA6_DEACC_GAP_BAR (1.0σ — the day's LARGER
              gauge reading beyond the bar; DIRECTION-NEUTRAL like the
              open_close_gap displacement day — a big up day is the
              blow-off, a big down day the sharp reversal) AND the
              CURVATURE GUARD: the trigger day must be a REAL
              ROLLOVER — its curvature (the slope's own one-row
              change, the slope-of-slope) turned NEGATIVE by >=
              EMA6_DEACC_MIN_CURV_PCT % of close (2026-12-12, user-
              directed "do not sell if curve is accelerating, or
              almost unchange, i.e., curvature changes signs"); an
              ACCELERATING day (positive curvature — the slope still
              rising) or an ALMOST-UNCHANGED day (|curvature| below
              the noise floor) never sells, and a NaN curvature (a
              NaN slope — warm-up head / join miss) is no reading =
              unchanged — the above-average climb's DEACCELERATION.
  BUY on T  = the exact MIRROR (the same-day user direction): the
              BELOW-AVERAGE run (prev_run_b >= the stretch minimum —
              the slope BELOW its own trailing average, slope ==
              average is a break) AND the same big-gap day AND the
              curvature turned POSITIVE by >= the noise floor — the
              below-average decline's DEACCELERATION (the fall's own
              rate turning up — the curve stops steepening downward).
  EVERY qualifying day fires (fired as defined — a second big day
  inside the same above/below-average run fires again; no episode
  dedup). The sides CANNOT both fire on one day (an above-average
  prev run and a below-average prev run are mutually exclusive). The
  events carry the above/below-average stretch's first day
  (cutoff_date = t - run), its length (stretch_days = run) and
  side_share 1.0; the recorded signal is the trigger day's gap in σ
  units vs signal_reference = EMA6_DEACC_GAP_BAR — the fires sit
  BEYOND the bar, so the history panel's excess is POSITIVE on every
  fire (rules 1/2 fire under theirs).

RULE 4 — no_jump (sub_type 6604, 2026-12-13, user-directed "add a new
family no jump, that is no action of sell nor buy if close to close has
a large gap; study stats by 2 year audit what std should be to set up
as threshold, proof by recent future extremes are coming near") — the
tier's NO-ACTION rule:
  gauge     the CLOSE gauge ALONE: |close - prev close| / close_sigma
            (the rule names close to close; rules 1-3 read the LARGER
            of the two gauges) — behind the EX-RIGHTS GUARD
            (``NoJumpRule.close_gauge``: a close-to-close move the
            board's daily limit cannot produce is NO reading — the
            stock series is unadjusted, so a bonus-share ex-date would
            otherwise read as a 50σ jump on a flat day);
  jump day  close reading > NO_JUMP_BAR (4.5σ) — beyond the bar, like
            rule 3's big-gap day, DIRECTION-NEUTRAL (an up jump and a
            down jump alike); a NaN σ (the warm-up head) or a non-finite
            reading (a zero-σ flat window — rule 3's corner — or the
            guard's capped move) is no reading;
  THE FIRE  every NEUTRAL jump day fires TWO rows — its BUY side and
            its SELL side — both at the fixed NEGATIVE confidence
            NO_JUMP_CONF_BP: NO BUY and NO SELL, the signal tier's
            no-action contract (advice AGAINST the action at this price,
            never the inverse action; the same day's no-action sub
            signal rules' shape). Not a measured edge and not a gate:
            the marker is the product, the magnitude a severity hint.
            SINCE THE PRIOR-KNOWLEDGE STUDY (the no-action rules below)
            the jump days whose side the earlier days resolve carry ONE
            row under their one-sided rule; this rule keeps the rest.
  THE BAR   was set by the 2-YEAR AUDIT before any code was written
            (temp_scripts/no_jump_study_2026-12-13.py, on the production
            prep at the tier's trailing 2Y σ over the three nightly
            scopes, window 2024-12-11..2026-12-11): the SMALLEST
            candidate whose jump days stay within the no-action rarity
            budget (3% of the days) in every scope AND whose next jump
            day comes within 5 traded rows at least twice as often as on
            the other days — 4.5σ: 1.6..2.6% of the days, the next
            extreme within 5 rows 33..47% of the time against 6..9%
            (x4.6..5.2), in every calendar year 2020..2026. The measured
            record rides config.NO_JUMP_AUDIT -> every rule row's
            ``audit`` block.
  EVENTS    signal = the close reading in σ units vs reference = the
            bar (excess positive); cutoff_date = the PREVIOUS jump day
            of the code (its first: the day itself); stretch_days = the
            traded rows from that previous jump to this one, inclusive;
            side_share = the jump-day share of that spacing window (two
            consecutive jump days are its only jump days, so 2 /
            stretch_days; 1.0 at a code's first jump).
  EVIDENCE  per (code, action): the cost of acting (the declined
            action's sign-aligned forward blend over the code's jump
            days, split by the jump's direction) + the near-extreme
            ladder (how often the next jump came within 1/2/3/5/10 rows
            vs the code's non-jump days). The rule row's validity reading
            is its own premise — the near rate within NO_JUMP_NEAR_DAYS
            rows reaching NO_JUMP_LIFT_MIN x the base rate over at least
            NO_JUMP_MIN_FIRES jump days (the three gap rules' reading is
            the signal tier's side bar; informationally only, both).
  THE HONEST ASYMMETRY (the audit's cost-of-acting leg, recorded on the
            rule row): the next extreme's direction is a coin flip
            (44..54% the same way) but BUYING a DOWN jump measured
            POSITIVE in every scope — the signal tier's standing rule
            (sharp falls revert). The same-day prior-knowledge study
            turned that split into the one-sided rules below; this rule
            stays direction-neutral on the days they leave.

THE NO-ACTION RULES (sub types 6605..6609, 2026-12-13, user-directed
"about no jump in custom analysis signals, study and add history 5d or
more day ema5 and ohlc and close to close gap as prior knowledge to
make no action decision, such as already observed large rise/falls in
earlier days, also study to improve the no action rules to increase
more actions; also study only what usually no action rules should be,
then implement as sub signal rules in custom signals"): the direction-
neutral no_jump BLOCKED both sides of every jump day; the study read
the PRIOR KNOWLEDGE on each jump day and found most of them
DIRECTION-RESOLVED — one side loses, the other pays:
  m        the EARLIER DAYS' OWN MOVE — the READ EMA6 over the prior 5
            traded rows (the jump day excluded; "ema5" read as the
            tier's existing EMA6, user-directed "let do ema6 or ma5" —
            the MA5 twin reproduced every reading; so did 10 / 20 rows);
  turnover the day's amount over its own prior 252-row mean;
  breadth  (etf) the share of the universe's codes jumping the same way
            that date — a LONE jump under 5% of them, a JOINED one at or
            over it (the no-action tier's "a trigger the market did not
            join" mechanism).
  THE DECISION RULE was fixed before the cross-tab was read
  (temp_scripts/no_action_prior_lib3.py): a side is blocked on a
  day-state only where its action LOSES — >= 5 of six lenses (row mean,
  row hit, DATE-EQUAL mean, the <= 2022 half, the >= 2023 half, >= 2/3
  of the measurable years), both halves agreeing, a material >= 30bp
  date-equal edge, >= 20 distinct dates; the other side is then free;
  anything less stays under no_jump; a line ships only if it holds at
  its neighbouring bars. THE TABLE (``no_action_rules`` — first match
  wins, every jump day lands in exactly one):
    no_climax_buy       6607  index UP jump on >= 3x its normal amount
                                — a volume-climax blow-off: NO BUY
    no_breakout_sell    6606  the UP jump that CONTINUES — index under
                                the climax bar, any stock up jump, an
                                ETF up jump the market joined that does
                                not land on an observed large rise: NO SELL
    no_capitulation_sell 6605 the DOWN jump that REVERTS — index on
                                light turnover (< 1.6x) or after an
                                observed large fall (EMA6 <= -4% over
                                the prior 5 rows), stock after one, an
                                ETF down jump the market joined or a
                                lone one without a large rise: NO SELL
    no_lone_jump_buy    6608  the ETF jump the market did NOT join (< 5%
                                of the universe the same way) — an UP
                                jump, or a DOWN jump after an observed
                                large rise: NO BUY
    no_panic_sell       6609  the usual rule BEYOND the jump day — an
                                ETF NON-jump day with the close >= 3%
                                below its EMA6: NO SELL (ships on etf
                                only: on index the >= 2023 half
                                collapses to the drift, on stock the
                                state IS the stock drift).
  A missing reading (no turnover history, a NULL EMA6, no breadth — a
  narrowed run without the universe frame) selects nothing. THE RULE
  ROW of a one-sided rule ships its declined side only; its validity
  reading is the no-action tier's own — the DECLINED action measured
  negative on the security's marked days over >= NO_ACTION_MIN_FIRES
  measured days; config.NO_ACTION_STUDY (the per-line measured record
  over 2020..2026 — the DECLINED action's blend, date-equal, both
  halves) rides every row. THE HONEST NEGATIVES (never re-propose as
  marks): "don't chase a run-up" is FALSE on ordinary days (after an
  observed large rise buying PAYS on all six lenses on index and etf —
  the move continues); the days right after a jump and a compressed
  prior path are no both-sided no-action state in any scope. THE
  EFFECT: jump-day marks 71,248 -> 43,029 (-39.6% — index 17,426 ->
  10,872, etf 32,522 -> 18,287, stock 21,300 -> 13,870), every freed
  action positive in both halves; the studies temp_scripts/
  no_action_prior_study_*.py + their .out.txt.

THE CONFIDENCE TIERS + THE TRIGGER ADJUSTMENTS (2026-12-12, user-
directed "design confidence adjustment in regard to the rules ... the
strength of curvature changes can boost/decrease signal confidence,
also, if prev slope is steep, on turning/deacceleration can also boost
signal confidence, study the rule semantic and make adjustment ...
should populate quite some num of signals not less than 20% of the
current rules"; the study temp_scripts/simple_conf_study_*.py — the
production prep replayed over the three nightly scopes, 2.42M rows, the
outcome the sign-aligned forward blend, every threshold picked on a
<=2022 / >=2023 time split AND its sign on each sec_type):
  what the study measured (the sign-aligned forward blend in bp — the
  final ladders measured on THIS engine's own features, studies 10/11) —
    * the deacceleration BUY's edge is the RECENT DROP, rising with the
      turn's strength: a 5-day EMA6 drop >= 2% keeps 39.5% / 37.4% /
      49.9% of the pre-change buy fires on index / etf / stock (the
      dropped no-drop slice measured the bare drift); the ladder runs
      -30..+292 — the crash band's full turn is +220bp pooled at a 67%
      hit rate, positive in every year of the window;
    * the deacceleration SELL's one robust loser is the rollover of an
      EXTENDED rally (10-day EMA6 move >= 4% without a spike): the
      dropped slice measured -50 / -70 / -50bp on index / etf / stock,
      negative in both time halves (65..79% of the sell fires kept);
      the steep-spike full turn is the strong class (+77bp pooled — "a
      steep prior slope rolling over fast");
    * the two gap rules have NO robustly better slice in their defined
      (fade) direction — the longer / steeper the stretch, the more it
      CONTINUES — so they keep their triggers (100% of their fires) and
      the measured ladder alone reports it (every ema6_slope_gap SELL
      tier is negative: -12..-110bp);
    * the curvature's strength is the FRACTIONAL TURN — the day's slope
      change against its own stretch's mean slope (>= 1 = a FULL turn:
      the change at least reverses the stretch's average slope); a bare
      sign flip is NOT the discriminator (the crash band: partial turn
      +85bp vs the full turn's +220bp), and the established climb's
      rollover carries no turn split at all (about -6bp either way).
  the design (RE-BASED 2026-12-13, user-directed "the signal
  confidence scores are too low, if there is a trigger, should be at
  least be greater than 1.0%" -> the MFE20 basis on every tier) —
  every fire carries the MEASURED MFE20 (bp) of its CONFIDENCE TIER:
  a small ordered ladder of strength classes per rule side
  (``ConfidenceSpec`` on the rule row's rule_params.confidence —
  name + condition + the per-sec_type measured MFE20 of each tier +
  the tier's SIGNED forward-blend edge (config.CONF_EDGE_BP — the
  record re-measured 2026-12-13 on the rule study's populations) +
  the confidence its fires record; the numbers ride config.
  CONF_BP). A stronger setup reads a higher confidence. The
  2026-12-12 basis (the tier's mean sign-aligned forward blend)
  measured these rules' edges at -110..+220bp on that day's
  populations — 48% of the fires recorded the silent-band 0 and only
  2.2% cleared 1.0% — so the confidence now reads the tier's mean MAX
  FAVORABLE EXCURSION within 20 traded rows (the best close in the
  signal's direction the trade actually offered): every tier measures
  192..1,158bp, every trigger above the 1.0% bar BY MEASUREMENT
  (never a floor; temp_scripts/custom_conf_mfe_ladders.py on the
  2026-12-12 caches, re-measured by temp_scripts/
  custom_rule_impl_ladders.py on the rule study's fires — the
  ladders below are that re-measure). An MFE is positive by
  construction, so the 2026-12-12 NO BUY / NO SELL reject semantics
  never trip under this basis — the signed record that drove them
  rides each tier's ``edge_bp`` on the rule row (a negative figure =
  the tier measured AGAINST the action: the confidence says what the
  move offered, the edge says whether acting on it paid on average).
  NOT a gate: nothing is suppressed by evidence — the population
  changes are definition changes only: the two trigger adjustments
  above and the 2026-12-13 rule study's conditions below (every rule
  side inside the 20% band).
  the ladders (MFE20 bp; the edge = the tier's signed forward blend) —
    ema6_slope_deacceleration BUY: the 5-day EMA6 drop band (mild
      2..4 / deep 4..6 / crash 6+ %) x the turn (partial / full) —
      monotone along both axes on index / etf, the crash band's full
      turn the strongest class (+1,125 pooled — every sec_type under
      1,000 fires); its edge is POSITIVE on every tier (+36..+297);
    ema6_slope_deacceleration SELL: the ORDERED 4-class ladder —
      established rollover (a 2..4% climb, not a spike; any turn) <
      partial turn (a spike or a young climb < 2%) < young climb full
      turn < steep-spike full turn (a stretch slope >= 2 sigma in a
      >= 2% climb — a steep prior slope rolling over fast); the MFE
      reading peaks at the steep-spike full turn (+732 / +779 /
      +944), the established rollover offers the least (+405 / +414 /
      +586); the edge reads -2..+142 on index / etf and negative on
      every stock tier;
    ema6_slope_gap + open_close_gap: the stretch LENGTH (5 | 6-10 |
      11-15 | 16+ days) — the ema6 gap buys RISE with the stretch
      (a longer falling stretch offers more: +369 -> +618 index),
      the sells FALL with it (the longer the rising stretch, the
      less it gives back within the month: +353 -> +192 index),
      open_close_gap roughly flat +368..+844; the ema6 gap sells
      measure negative on every tier (the fade direction is measured
      out), the open_close_gap buys +15..+44 on its populated tiers.
  the strength machinery (``_attach_slope_strength``, whole-frame
  grouped GPU ops): the 5-/10-day EMA6 move (the summed EMA6 slope —
  "the recent movement"), the slope's own trailing sigma (steepness),
  and the stretch's MEAN slope over its last <= STRETCH_SLOPE_MAX_DAYS
  days (a capped window assembled from shifted cumulative sums — no
  variable-length gather, the cudf-dtypes boundary rule; the study's
  full-run mean and this capped twin measure the same ladders).

THE 2026-12-13 RULE STUDY (user-directed "in analysis signals custom,
there are many signals not evidently good, now base on the existing
rules, study improvements such as for curvature, ok to add 1 skip day as
tolerance, or there is observed large close to close drop/rise, study
more to loosen/tighten rules by adding more conditions to improve signal
performance, however, should keep roughly the same num of signals within
20% signal count changes"; the study temp_scripts/custom_rule_study_*.
py — the production prep replayed over the three nightly scopes, 2.42M
rows, on the CURRENT σ definition; the outcome the sign-aligned forward
blend BEYOND each sec_type's own drift, every bar held on both time
halves and all three sec_types; config carries the constants + the
measured table). What changed, per rule:
  ema6_slope_deacceleration SELL  — LOOSENED by the 1-SKIP TOLERANT
      stretch (EMA6_DEACC_SKIP_DAYS: the >= 2 above-average days may
      wrap ONE non-conforming day — a pause inside the run; a closed
      form over three shifted strict runs, ``_tolerant_stretch``) and
      TIGHTENED by the CLOSE-TO-CLOSE bar (EMA6_DEACC_SELL_CC_BAR: the
      big day must also move beyond 1σ close-to-close — a big
      open-to-close body alone measured +3bp). The turn stays on the
      trigger day, and the spike / full-turn strength keeps reading the
      STRICT stretch (the tolerant-only spike rollover of an extended
      rally measured -152bp — never a spike, so the extended-rally bar
      holds).
  ema6_slope_deacceleration BUY   — LOOSENED by the DAY-BEFORE TURN
      (EMA6_DEACC_BUY_TURN_LAG: the curvature may have turned positive
      on the trigger day OR the row before it — the day-before turn
      over a STRICT prev stretch only; over a paused one it measured
      -38bp) and TIGHTENED by the 10-DAY DROP FLOOR
      (DEACC_BUY_DROP10_MIN_PCT) and the CLOSE-POSITION bar
      (DEACC_BUY_CLOSE_POS_MAX: a trigger day closing in the top 15% of
      its range measured -21bp).
  the two gap rules — TRIGGER-DAY DROP conditions (the episode's first
      quiet / narrow day decides; one that fails its condition emits
      NOTHING — re-timing the fire to the episode's next quiet day adds
      the measured bad later-quiet days, -10..-68bp): the BUY's close
      below TRIG_CLOSE_POS_MAX of the day's range, the SELL's turnover
      under TRIG_TURNOVER_MAX x its trailing TURNOVER_MEAN_WINDOW-row
      mean. They remain the weak pair (ema6_slope_gap stays negative in
      excess): a quiet day inside a trend stretch is a CONTINUATION
      pattern, and no drop inside the 20% budget reaches a positive
      excess there.
The events of a tolerant stretch carry its span (cutoff_date /
stretch_days — the skipped day included) and its conforming-day share
(side_share < 1); the strength features (the fractional turn, the spike)
read the strict stretch only, so a tolerant-only fire is a PARTIAL turn
and never a spike by construction.

The recorded signals: every rule records the trigger day's gap in
sigma units (the larger gauge reading; rules 1/2 fire UNDER the
rule's bar, rule 3 BEYOND it); the evidence is the informational
per-(code, action) forward-blend digest (n / dir_ave_pct / hit_rate
over config's fixed blend, sign-aligned — no gate, no verdict) over
the FIRED rows. The CELL MIGRATION (2026-12-11, user-directed) stamps
the frame with the
code's own trend classification (``analysis.trends.attach_trend`` —
the whole-frame grouped helper every family's prepare_frame runs):
each EVENT carries its day's trend as context (the history panel's
chip) — but the RULES measure ONE pooled population per (code,
action) and stamp BOTH context axes the constant pooled 4 'all'
(user-directed the same day "in simple, no trend, just all" — the
sparse-population convention, trend 4 + regime 4; the evidence does
not split by trend).
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from _common.df_utils import grouped_rolling_agg, grouped_shift, host_array
from _common.labels import SEC_TYPE_CODE
from analysis.analysis_signals.config import (
    CONFIDENCE_CAP_PCT,
    GATE_DIR_AVE_MIN,
    REJECT_DIR_AVE_MAX,
)
from analysis.trends import attach_trend

from . import config as cfg

# the confidence's framework bars, in integer basis points (ONE
# definition with the signal tier): the positive clamp's cap and the
# negative-confidence REJECT bar. Under the MFE20 confidence basis
# (2026-12-13) no tier can measure negative — the reject/silent-band
# clamps stay for the contract but never trip; the SIGNED record that
# would have driven them rides each tier's `edge_bp` (config.
# CONF_EDGE_BP) on the rule row instead.
CONF_CAP_BP = int(round(CONFIDENCE_CAP_PCT * 100.0))
REJECT_BP = int(round(REJECT_DIR_AVE_MAX * 10000.0))


class ConfTier(BaseModel):
    """One CONFIDENCE TIER of a rule side — a strength class of the
    rule's fires: its ordinal ``code`` (the engine's tier assignment),
    the plain-language ``name`` + ``condition``, ``bp`` — the MEASURED
    MFE20 (basis points) of the tier's fires on the rule row's own
    sec_type (config.CONF_BP; the tier's mean max favorable excursion
    within 20 traded rows — what the setup typically offers),
    ``edge_bp`` — the tier's SIGNED forward-blend edge on the same
    cells (config.CONF_EDGE_BP; the measured record, re-measured
    2026-12-13 on the rule study's populations: a negative figure =
    the tier measured against the action), and
    ``confidence`` — what the tier's fires RECORD (``tier_confidence``:
    the bp — an MFE is positive by construction, so the recorded value
    is always the tier's own figure)."""

    code: int
    name: str
    condition: str
    bp: int
    edge_bp: int
    confidence: int


def tier_confidence(bp: int) -> int:
    """A tier's measured value (bp) -> the confidence its fires record
    (the signal tier's two clamps): [0, CONF_CAP_BP] on the positive
    side; NEGATIVE (the reject tier — NO BUY / NO SELL) only strictly
    below REJECT_BP, where the silent band [REJECT_BP, 0) reads 0. An
    MFE20 tier is positive by construction — the negative branch never
    trips under the 2026-12-13 basis; it stays for the clamp
    contract."""
    if bp < REJECT_BP:
        return max(bp, -CONF_CAP_BP)
    return min(max(bp, 0), CONF_CAP_BP)


class ConfidenceSpec(BaseModel):
    """The rule side's confidence design — what a fire's ``confidence``
    bp means and how each tier was measured (the rule_params JSONB
    ``confidence`` block). Each tier's ``bp`` is the STUDY's measured
    MFE20 on this row's own sec_type (config.CONF_BP — the 2026-12-13
    basis, user-directed: a trigger's confidence should exceed 1.0%;
    every tier measures 192..1,158bp), ``edge_bp`` the SIGNED
    forward-blend record on the same cells (config.CONF_EDGE_BP) and
    ``confidence`` the value its fires record (``tier_confidence``) —
    informational like the rest of the tier's evidence."""

    kind: str = "tier_mfe20"  # the confidence = the tier's measured
                              # MFE20 (bp) — the best move in the
                              # signal's direction within 20 sessions
    value_unit: str = "bp"
    reject_bar_bp: int = REJECT_BP      # the framework clamp's bar (the
                                        # signal tier's REJECT_DIR_AVE_MAX;
                                        # no MFE tier can sit below it)
    cap_bp: int = CONF_CAP_BP           # the positive clamp's cap
    factors: dict[str, float | tuple[float, ...]]  # the trigger / tier
                                                  # constants
    tiers: tuple[ConfTier, ...]    # ordered by tier code

    def confidence_for(self, tier_codes: np.ndarray) -> np.ndarray:
        """The per-event confidence (int bp) of the tier codes."""
        table = np.array([t.confidence for t in self.tiers], dtype=np.int64)
        return table[np.clip(np.asarray(tier_codes, dtype=np.int64),
                             0, len(self.tiers) - 1)]

    def to_json(self) -> str:
        return json.dumps(self.model_dump(), ensure_ascii=False)


class SideEvidence(BaseModel):
    """The informational measured digest of one (code, action) side —
    the forward-blend stats over the side's fired signals (sign-aligned:
    positive dir_ave = the action was right; NO gate — informational
    only; the is_valid reading is derived from it at the rules
    step)."""

    n: int = 0
    dir_ave_pct: float | None = None
    hit_rate: float | None = None
    through: str | None = None  # ISO date of the newest measured fire


class GateDigest(BaseModel):
    """The informational VALIDITY digest of one rule row — the signal
    tier's side bar restated (percent units, matching
    SideEvidence.dir_ave_pct) + whether the measured evidence cleared
    it. NEVER a gate: the tier fires as defined regardless."""

    dir_ave_bar: float  # the side's bar in % (buy 0.25 / sell 0.0)
    passed: bool


# ---------------------------------------------------------------------------
# the no_jump rule's payloads (rule 4, sub_type 6604, 2026-12-13)
# ---------------------------------------------------------------------------

class NoJumpNearLeg(BaseModel):
    """One horizon of the no_jump evidence — the near-extreme reading of
    one code: on its jump days whose next ``days`` rows are realized,
    how often the NEXT jump day came within them (``rate``) against the
    same reading on the code's non-jump days (``base``); ``lift`` =
    rate / base — the rule's premise ("future extremes come near")
    measured on this security."""

    days: int
    n: int = 0
    rate: float | None = None
    base: float | None = None
    lift: float | None = None


class NoJumpDirection(BaseModel):
    """What acting on ONE direction of a code's jump days measured — the
    declined action's sign-aligned forward blend over its UP (or its
    DOWN) jump days: the cost of acting, split by the jump's way."""

    n: int = 0
    dir_ave_pct: float | None = None
    hit_rate: float | None = None


class NoJumpEvidence(SideEvidence):
    """The no_jump rule's informational digest of one (code, action)
    side. The inherited fields are the COST OF ACTING on the code's jump
    days (the declined action, sign-aligned, all its jump days);
    ``near`` is the near-extreme ladder, ``up`` / ``down`` the cost
    split by the jump's direction, ``median_days_to_next`` the typical
    spacing of the code's jump days."""

    up: NoJumpDirection = Field(default_factory=NoJumpDirection)
    down: NoJumpDirection = Field(default_factory=NoJumpDirection)
    near: tuple[NoJumpNearLeg, ...] = ()
    median_days_to_next: float | None = None


class NoJumpGate(BaseModel):
    """The no_jump rule's INFORMATIONAL validity reading — the rule's own
    premise on this security: on its jump days the near-extreme rate
    within ``near_days`` rows reaches ``lift_min`` times its base rate
    over at least ``min_fires`` measured jump days. NEVER a gate (the
    tier fires as defined). The three gap rules' reading is the signal
    tier's side bar; a no-action rule's is its premise."""

    near_days: int
    lift_min: float
    min_fires: int
    n: int
    lift: float | None
    passed: bool


class NoJumpAuditSweep(BaseModel):
    """One candidate bar of the 2-year audit — POOLED over the three
    nightly scopes: the share of the days it flags, the near-extreme
    rate within 5 rows and the base rate."""

    bar: float
    share: float
    near: float
    base: float


class NoJumpAuditScope(BaseModel):
    """The chosen bar's reading on one nightly scope."""

    sec_type: str
    jump_days: int
    share: float
    near: float
    base: float
    lift: float


class NoJumpAuditHorizon(BaseModel):
    """The near-extreme ladder at the chosen bar (pooled): one horizon."""

    rows: int
    near: float
    base: float


class NoJumpAuditCost(BaseModel):
    """The measured cost of acting on a jump day — a BUY's sign-aligned
    forward blend over one scope's UP / DOWN jump days."""

    sec_type: str
    direction: str
    n: int
    dir_ave_pct: float
    hit_rate: float


class NoJumpAudit(BaseModel):
    """The 2-YEAR AUDIT that set NO_JUMP_BAR — the measured record every
    no_jump rule row carries (config.NO_JUMP_AUDIT validated at the
    rule's construction): the audit window, the selection rule's two
    legs (rarity_max / near_days + lift_min), the sweep over the
    candidate bars, the per-scope reading at the chosen bar, the
    near-extreme ladder, the lift in every calendar year 2020..2026 and
    the measured cost of acting."""

    window_start: str
    window_end: str
    window_years: int
    rarity_max: float
    near_days: int
    lift_min: float
    sweep: tuple[NoJumpAuditSweep, ...]
    scopes: tuple[NoJumpAuditScope, ...]
    horizons: tuple[NoJumpAuditHorizon, ...]
    per_year_lift: dict[str, tuple[float, ...]]
    cost_of_acting: tuple[NoJumpAuditCost, ...]


class NoJumpParams(BaseModel):
    """The constant rule definition + the measured evidence of one
    (code, action) no_jump rule row — the rule_params JSONB payload. The
    σ construction is the shared GAP_STD_WINDOW / GAP_STD_MIN_PERIODS
    one; the recorded signal (the day's close-to-close gap in σ units)
    fires BEYOND the bar — reference = the bar, excess positive."""

    kind: str = "no_jump"
    gap_bar: float
    gap_std_window: int
    gap_std_min_periods: int
    confidence_bp: int       # the fixed NEGATIVE confidence every fire
                             # records (NO BUY / NO SELL — not a measured
                             # edge)
    near_days: int           # the proof horizon (traded rows)
    audit: NoJumpAudit       # the 2-year audit that set the bar
    condition: str
    gate: NoJumpGate         # the premise reading (informational)
    performance: NoJumpEvidence   # what acting on a jump day measured

    def to_json(self) -> str:
        return json.dumps(self.model_dump(), ensure_ascii=False)


class NoActionStudyCell(BaseModel):
    """One line of THE STUDY's measured record — what the DECLINED action
    measured on the scope's own marked days: its sign-aligned forward
    blend (NEGATIVE = the action lost, the mark's justification), row
    weighted and DATE-EQUAL (each (scope, date) counts once — a
    market-wide state stamps hundreds of codes the same day), its two
    time halves and how many of the six lenses said it lost. The no_jump
    rows carry the BUY's reading of the neutral remainder (both sides
    stay blocked — no halves, no legs)."""

    sec_type: str
    rule: str
    n: int
    dates: int
    dir_ave_bp: float
    deq_bp: float
    hit_rate: float
    h1_bp: float | None = None     # the <= 2022 half
    h2_bp: float | None = None     # the >= 2023 half
    legs_lost: int | None = None   # of the six lenses


class NoActionStudy(BaseModel):
    """THE PRIOR-KNOWLEDGE STUDY behind the no-action table (config.
    NO_ACTION_STUDY validated at each one-sided rule's construction —
    the measured record every no-action rule row carries): the window,
    the decision rule fixed before the cross-tab was read, the per-line
    readings and the honest negatives."""

    window_start: str
    window_end: str
    resolution_rule: str
    cells: tuple[NoActionStudyCell, ...]
    negatives: tuple[str, ...]


class NoActionGate(BaseModel):
    """A ONE-SIDED no-action rule's INFORMATIONAL validity reading on this
    security: the DECLINED action measured NEGATIVE (it lost) on the
    security's own marked days over at least ``min_fires`` measured days.
    NEVER a gate (the rule marks as defined) — the no-action tier's own
    reading (measured harm, not plausibility), the no_jump premise's
    counterpart on a one-sided rule."""

    declined: str          # 'buy' / 'sell' — the action advised against
    bar_pct: float         # the declined action's blend must sit BELOW it
    min_fires: int
    n: int
    dir_ave_pct: float | None
    hit_rate: float | None
    passed: bool


class NoActionParams(BaseModel):
    """The constant rule definition + the measured evidence of one
    (code, action) ONE-SIDED no-action rule row — the rule_params JSONB
    payload. ``performance`` is what the DECLINED action measured on this
    security's marked days (sign-aligned: positive = acting paid); the
    recorded signal fires BEYOND ``gap_bar`` in σ units (``value_unit``
    'sigma') — the panic rule records the close's distance below its EMA6
    in % against its own bar (``value_unit`` 'pct')."""

    kind: str
    declined: str
    gap_bar: float
    gap_std_window: int
    gap_std_min_periods: int
    confidence_bp: int       # the fixed NEGATIVE confidence every fire
                             # records (NO BUY / NO SELL — not a measured
                             # edge)
    value_unit: str = "sigma"
    factors: dict[str, float | int | None]   # the line's own bars
    condition: str
    study: NoActionStudy     # the measured record behind the table
    gate: NoActionGate
    performance: SideEvidence

    def to_json(self) -> str:
        return json.dumps(self.model_dump(), ensure_ascii=False)


class OpenCloseGapParams(BaseModel):
    """The constant rule definition + the measured evidence of one
    (code, action) open_close_gap rule row — the rule_params JSONB
    payload (pydantic at the boundary, model_dump into the row
    dict)."""

    kind: str = "open_close_gap"
    gap_bar: float
    gap_std_window: int
    gap_std_min_periods: int
    displacement_bar: float
    displacement_alt_bar: float
    displacement_alt_days: int
    stretch_min_days: int
    stretch_majority: float
    stretch_max_days: int
    # the trigger-day DROP conditions (the 2026-12-13 rule study — the
    # constants also ride the confidence block's factors)
    close_pos_max: float        # the BUY's first quiet day must NOT
                                # close in the top (1 - this) of its range
    turnover_max: float         # the SELL's first quiet day's turnover
                                # must stay under this x its trailing mean
    turnover_mean_window: int   # that mean's trailing rows (the day in)
    turnover_mean_min_periods: int  # its warm-up
    confidence: ConfidenceSpec  # the stretch-length confidence tiers
                                # (2026-12-12)
    value_unit: str = "sigma"
    condition: str
    gate: GateDigest
    performance: SideEvidence

    def to_json(self) -> str:
        return json.dumps(self.model_dump(), ensure_ascii=False)


class Ema6SlopeGapParams(BaseModel):
    """The constant rule definition + the measured evidence of one
    (code, action) ema6_slope_gap rule row — the rule_params JSONB
    payload (the σ construction is the shared GAP_STD_WINDOW /
    GAP_STD_MIN_PERIODS one; the bar and the stretch are this rule's
    own constants; the EMA6 is the READ tech_stats column)."""

    kind: str = "ema6_slope_gap"
    gap_bar: float
    gap_std_window: int
    gap_std_min_periods: int
    ema_span: int
    ma_kind: str = "ema"  # the EMA6 construction (2026-12-11 SMA -> EMA,
                          # 2026-12-12 span 5 -> the read tech_stats ema6)
    slope_stretch_days: int
    # the trigger-day DROP conditions (the 2026-12-13 rule study — the
    # constants also ride the confidence block's factors)
    close_pos_max: float        # the BUY's first narrow day must NOT
                                # close in the top (1 - this) of its range
    turnover_max: float         # the SELL's first narrow day's turnover
                                # must stay under this x its trailing mean
    turnover_mean_window: int   # that mean's trailing rows (the day in)
    turnover_mean_min_periods: int  # its warm-up
    confidence: ConfidenceSpec  # the stretch-length confidence tiers
                                # (2026-12-12)
    value_unit: str = "sigma"
    condition: str
    gate: GateDigest
    performance: SideEvidence

    def to_json(self) -> str:
        return json.dumps(self.model_dump(), ensure_ascii=False)


class Ema6SlopeDeaccelerationParams(BaseModel):
    """The constant rule definition + the measured evidence of one
    (code, action) ema6_slope_deacceleration rule row — the
    rule_params JSONB payload. The σ construction is the shared
    GAP_STD_WINDOW / GAP_STD_MIN_PERIODS one; the bar, the
    above/below-average stretch and the EMA6 are this rule's own
    constants (the EMA6 the READ tech_stats column); the recorded
    signal (the trigger day's gap in σ units) fires BEYOND the bar —
    reference = the bar, excess positive."""

    kind: str = "ema6_slope_deacceleration"
    gap_bar: float
    gap_std_window: int
    gap_std_min_periods: int
    ema_span: int
    ma_kind: str = "ema"  # the EMA6 construction (2026-12-12: the read
                          # tech_stats ema6)
    slope_avg_window: int       # the slope's own trailing-mean window
    slope_avg_min_periods: int  # its warm-up head
    slope_avg_stretch_days: int  # "at least two days" above/below average
    min_curv_pct: float         # the curvature guard's noise floor
                                # (percent of close): the trigger day's
                                # curvature (the slope's own one-row
                                # change) must have turned AGAINST the
                                # stretch by at least this — NEGATIVE
                                # on the sell side (the above-average
                                # climb rolling over), POSITIVE on the
                                # buy side (the below-average decline
                                # deaccelerating); an accelerating or
                                # almost-unchanged day never fires
    # the TRIGGER ADJUSTMENTS + the strength machinery (2026-12-12
    # study — the constants also ride the confidence block's factors)
    buy_drop_min_pct: float     # the BUY fires only when the 5-day EMA6
                                # move is <= -this (a real recent drop)
    buy_drop_bands_pct: tuple[float, float]   # the BUY ladder's drop
                                # bands: mild / deep / crash
    sell_young_bar_pct: float   # the SELL ladder's young-climb bar (the
                                # 10-day EMA6 move below it = young)
    sell_ext_bar_pct: float     # the SELL trigger's EXTENDED-rally bar:
                                # at/above it the rollover does not
                                # sell unless the climb is a spike
    spike_slope_z: float        # the vertical-spike bar: the stretch's
                                # mean slope in its own trailing sigma
    slope_sig_window: int       # that sigma's trailing window / warm-up
    slope_sig_min_periods: int  # (shifted 1 — the σ-gauge convention)
    stretch_slope_max_days: int  # the stretch's mean slope reads its
                                # last <= this many days (the fractional
                                # turn's yardstick + the steepness)
    # the 2026-12-13 rule study's conditions (the constants also ride
    # the confidence block's factors)
    skip_days: int              # the prev stretch's SKIP tolerance: the
                                # conforming days may wrap this many
                                # non-conforming days (0 = strict)
    sell_cc_bar: float          # the SELL's close-to-close bar (σ; 0 =
                                # none): the big day must ALSO move
                                # beyond it close-to-close
    buy_turn_lag: int           # the BUY's curvature turn may sit this
                                # many rows before the trigger (over a
                                # STRICT prev stretch; 0 = trigger day only)
    buy_drop10_min_pct: float   # the BUY's 10-day EMA6 drop floor
    buy_close_pos_max: float    # the BUY's trigger day must NOT close in
                                # the top (1 - this) of its day's range
    confidence: ConfidenceSpec  # the side's ladder (the factors repeat
                                # the constants above)
    value_unit: str = "sigma"
    condition: str
    gate: GateDigest
    performance: SideEvidence

    def to_json(self) -> str:
        return json.dumps(self.model_dump(), ensure_ascii=False)


# ---------------------------------------------------------------------------
# the confidence ladders' shared vocabulary
# ---------------------------------------------------------------------------

#: the sec_type code -> word (the per-sec_type bp table's key;
#: _common.labels.SEC_TYPE_CODE reversed)
_SEC_TYPE_WORD: dict[int, str] = {code: word for word, code
                                  in SEC_TYPE_CODE.items()}

#: the STRETCH-LENGTH confidence tiers the two gap rules read (tier
#: code -> (name, condition)) — the ladder's bp rides config.CONF_BP.
#: For the sells the measured edge DEcreases with the stretch: the
#: longer the rising stretch, the more it continues (the 2026-12-12
#: study).
LEN_TIERS: dict[int, tuple[str, str]] = {
    0: ("stretch 5d", "the qualifying stretch is exactly the minimum "
                       "5 traded days long"),
    1: ("stretch 6-10d", "the qualifying stretch is 6-10 traded days long"),
    2: ("stretch 11-15d", "the qualifying stretch is 11-15 traded days long"),
    3: ("stretch 16d+", "the qualifying stretch is 16+ traded days long"),
}


def len_tier_codes(stretch_days: np.ndarray) -> np.ndarray:
    """The stretch-length tier of each event (config.LEN_TIER_EDGES:
    5 | 6-10 | 11-15 | 16+)."""
    return np.digitize(np.asarray(stretch_days, dtype=np.float64),
                      cfg.LEN_TIER_EDGES)


class CustomRule(ABC):
    """The CUSTOM tier's rule contract: one class per rule (the
    class-first convention — a new rule is a subclass, never a branch
    in shared code), exposing the identity the rules step writes (sub
    type + entry name + the SIDES the rule fires — the rules step
    writes one row per declared side; the 2026-12-12 rename made the
    deacceleration rule two-sided, so the three gap / EMA6 rules ship
    BOTH sides; a one-sided no-action rule ships its DECLINED side
    only, ``NoActionRule``) and
    the params/condition builders the rule rows carry.

    THE CONFIDENCE (2026-12-13 re-basis, user-directed "a trigger's
    confidence should exceed 1.0%"): every fire carries the measured
    MFE20 (bp) of its CONFIDENCE TIER — the tier's mean max favorable
    excursion within 20 traded rows (config.CONF_BP; every tier
    measures 192..1,158bp, so every trigger reads above 1.0% by
    measurement) — the ladder's vocabulary is the rule's ``conf_tiers``
    (per action: tier code -> (name, condition)), its numbers
    config.CONF_BP[``conf_kind``] per sec_type; ``conf_bp`` prices a
    rule's fired events and ``confidence_spec`` documents the ladder on
    the rule row (each tier also carries its SIGNED forward-blend edge,
    config.CONF_EDGE_BP — the measured record, re-measured 2026-12-13
    on the rule study's populations, negative on the measured-out fade
    tiers)."""

    sub_type_code: int
    rule_entry: str
    #: the actions the rule can fire (the rules step's row sides) —
    #: BOTH by default (the three gap / EMA6 rules are two-sided; the
    #: retired sell-only ema6_slope_drop was the first narrower one; the
    #: one-sided no-action rules declare their DECLINED side).
    sides: tuple[int, ...] = (cfg.ACTION_BUY, cfg.ACTION_SELL)
    #: the rule's ladder in config.CONF_BP
    conf_kind: str = ""
    #: per action — the ladder's vocabulary, tier code -> (name, condition)
    conf_tiers: dict[int, dict[int, tuple[str, str]]] = {}
    #: the trigger / tier constants the rule row's confidence block
    #: documents
    conf_factors: dict[str, float | tuple[float, ...]] = {}

    @abstractmethod
    def compute(self, frame: pd.DataFrame) -> tuple[
            pd.DataFrame, dict[tuple[str, int], SideEvidence]]:
        """The rule over the fetched [code, date, open, close] frame —
        (events, evidence) in the SIGNALS_OUT_COLUMNS / SideEvidence
        shapes."""

    @abstractmethod
    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""

    @abstractmethod
    def build_params(self, gate: GateDigest, ev: SideEvidence,
                     action_code: int) -> BaseModel:
        """The row's constant definition + evidence + the side's
        confidence ladder (the rule_params payload's pydantic model;
        model_dump-ed at the write boundary)."""

    # -- the confidence ladder ----------------------------------------------

    def conf_bp(self, action_code: int, tier_codes: np.ndarray) -> np.ndarray:
        """The per-event confidence (int bp): the RECORDED confidence
        of each event's tier on this rule's sec_type — the tier's
        measured MFE20 (config.CONF_BP) through ``tier_confidence``
        (an MFE is positive by construction — the reject/silent-band
        clamps never trip)."""
        side = "buy" if action_code == cfg.ACTION_BUY else "sell"
        table = cfg.CONF_BP[self.conf_kind][side]
        column = np.array([tier_confidence(tier[self.sec_type])
                           for tier in table], dtype=np.int64)
        codes = np.clip(np.asarray(tier_codes, dtype=np.int64),
                        0, len(column) - 1)
        return column[codes]

    def conf_bp_mixed(self, action_codes: np.ndarray,
                      tier_codes: np.ndarray) -> np.ndarray:
        """``conf_bp`` over ONE event stream carrying both actions (each
        event priced on its own side's ladder)."""
        actions = np.asarray(action_codes, dtype=np.int64)
        return np.where(actions == cfg.ACTION_BUY,
                        self.conf_bp(cfg.ACTION_BUY, tier_codes),
                        self.conf_bp(cfg.ACTION_SELL, tier_codes))

    def confidence_spec(self, action_code: int) -> ConfidenceSpec:
        """The side's ladder for the rule row (the confidence block)."""
        side = "buy" if action_code == cfg.ACTION_BUY else "sell"
        table = cfg.CONF_BP[self.conf_kind][side]
        edge_table = cfg.CONF_EDGE_BP[self.conf_kind][side]
        vocab = self.conf_tiers.get(action_code, {})
        tiers = tuple(
            ConfTier(code=code, name=name, condition=condition,
                     bp=int(table[code][self.sec_type]),
                     edge_bp=int(edge_table[code][self.sec_type]),
                     confidence=tier_confidence(int(table[code][self.sec_type])))
            for code, (name, condition) in sorted(vocab.items()))
        return ConfidenceSpec(factors=dict(self.conf_factors), tiers=tiers)

    # -- the rule row's payload ---------------------------------------------

    def empty_evidence(self) -> SideEvidence:
        """The evidence of a side that never fired — a rule row ships for
        the security whether or not the rule fired there."""
        return SideEvidence()

    def row_params(self, ev: SideEvidence,
                   action_code: int) -> tuple[BaseModel, bool]:
        """The rule row's rule_params payload + its informational
        validity reading: the signal tier's SIDE BAR restated over the
        side's fired signals (never a suppressor — the tier fires as
        defined). The reading rides the payload's ``gate`` block."""
        action_word = ("buy" if action_code == cfg.ACTION_BUY else "sell")
        bar_pct = GATE_DIR_AVE_MIN[action_word] * 100.0
        passed = (ev.dir_ave_pct is not None
                  and ev.dir_ave_pct >= bar_pct)
        params = self.build_params(
            GateDigest(dir_ave_bar=round(bar_pct, 4), passed=passed),
            ev, action_code)
        return params, bool(passed)


# ---------------------------------------------------------------------------
# the shared frame preparation (both rules' value columns)
# ---------------------------------------------------------------------------

def prepare_gap_frame(
    frame: pd.DataFrame,
    gap_std_window: int = cfg.GAP_STD_WINDOW,
    gap_std_min_periods: int = cfg.GAP_STD_MIN_PERIODS,
) -> pd.DataFrame:
    """The shared GPU phases on the fetched [code, date, open, high,
    low, close, trading_amount, ema6] frame (the (code, date) ASC order
    is the fetch's contract): the code's own TREND classification
    (``attach_trend`` — needs the ``price`` alias of close), then the
    two σ gauges and the day's gap reading (the LARGER gauge), the
    trigger-day features (the close position, the turnover ratio), then
    the informational forward blend — whole-frame grouped ops only
    (cudf-dtypes).

    Adds: ``trend`` (the fire-day context), ``sigma`` (the body gauge's
    shifted trailing std), ``close_shift`` (prev close), ``close_sigma``
    (the close-to-close gauge's), ``gap_sig`` (the day's gap reading),
    ``close_pos`` + ``amt_ratio`` (the trigger-day conditions' readings,
    2026-12-13), ``blend`` + ``blend_ok`` (the evidence's forward blend
    over the fixed weights, the full-20d-realized flag).
    """
    work = frame.copy()
    work["price"] = work["close"]
    work = attach_trend(work)
    work["body"] = work["close"] - work["open"]
    work["gap"] = work["body"].abs()
    # the σ gauges: per gauge, the trailing rolling std of that
    # gauge's own magnitudes, SHIFTED one row (no look-ahead — the
    # trigger day's own move must not set its own bar; the grouped
    # shift keeps the shift inside each code)
    work["_sigma_raw"] = grouped_rolling_agg(
        work, "code", "gap", gap_std_window,
        min_periods=gap_std_min_periods, agg="std", ddof=0)
    grouped_shift(work, "code", "_sigma_raw", periods=1,
                  out_names=["sigma"])
    sigma = work["sigma"]
    grouped_shift(work, "code", "close", periods=1)  # adds close_shift
    prev_close = work["close_shift"]
    work["_close_gap"] = (work["close"] - prev_close).abs()
    work["_close_sigma_raw"] = grouped_rolling_agg(
        work, "code", "_close_gap", gap_std_window,
        min_periods=gap_std_min_periods, agg="std", ddof=0)
    grouped_shift(work, "code", "_close_sigma_raw", periods=1,
                  out_names=["close_sigma"])
    close_sigma = work["close_sigma"]
    # the day's gap in σ units: the LARGER gauge reading (one
    # predicate serves every clause — "> x" = either gauge beyond,
    # "< x" = both quiet; NaN propagates through the warm-up head)
    body_sig = work["gap"] / sigma
    close_sig = work["_close_gap"] / close_sigma
    work["gap_sig"] = np.maximum(body_sig, close_sig)
    # the TRIGGER-DAY features the 2026-12-13 rule conditions read
    # (elementwise + one grouped rolling mean — linear in the rows, like
    # the σ gauges): the CLOSE POSITION inside the day's range (a
    # one-price day — high == low — or a missing bound reads NaN = no
    # reading) and the day's TURNOVER vs its own trailing mean (the last
    # TURNOVER_MEAN_WINDOW rows INCLUDING the day, min
    # TURNOVER_MEAN_MIN_PERIODS finite readings — a shorter or missing
    # history reads NaN = no reading)
    rng = work["high"] - work["low"]
    work["close_pos"] = (work["close"] - work["low"]) / rng.where(rng > 0.0)
    work["_amt_mean"] = grouped_rolling_agg(
        work, "code", "trading_amount", cfg.TURNOVER_MEAN_WINDOW,
        min_periods=cfg.TURNOVER_MEAN_MIN_PERIODS, agg="mean")
    work["amt_ratio"] = work["trading_amount"] / work["_amt_mean"]
    # the informational forward blend (the signal tier's fixed
    # weights over 0/3/5/10/20d; the 0-day term is 0 by definition)
    blend = None
    for days, weight in zip(cfg.FORWARD_BLEND_DAYS,
                            cfg.FORWARD_BLEND_WEIGHTS):
        if days == 0 or weight == 0.0:
            continue
        grouped_shift(work, "code", "close", periods=-days,
                      out_names=[f"fwd_{days}"])
        fwd = work[f"fwd_{days}"] / work["close"] - 1.0
        blend = weight * fwd if blend is None else blend + weight * fwd
    work["blend"] = blend if blend is not None else 0.0
    last_h = cfg.FORWARD_BLEND_DAYS[-1]
    grouped_shift(work, "code", "close", periods=-last_h,
                  out_names=["fwd_last"])
    work["blend_ok"] = work["fwd_last"].notna()
    return work


def materialize_gap_events(
    ev_codes: list[str],
    ev_dates: list,
    ev_actions: list[int],
    ev_trends: list[int],
    ev_signal: list[float],
    ev_cutoffs: list,
    ev_days: list[int],
    ev_share: list[float],
    sec_type_code: int,
    sub_type_code: int,
    signal_reference: float,
    ev_conf: list[int] | np.ndarray,
) -> pd.DataFrame:
    """The events frame in the SIGNALS_OUT_COLUMNS shape — the REAL
    DataFrame ctor exit of a rule's host boundary (the date arrays are
    raw host datetime64[us], unwrapped once at entry). One row per
    trigger; the rule's identity (sub type + the recorded reference)
    stamps every row, ``ev_conf`` is each fire's confidence — the
    measured edge (int bp) of its confidence tier (2026-12-12)."""
    real_pd = getattr(pd, "_fsproxy_slow", pd)
    if not ev_codes:
        return real_pd.DataFrame(columns=cfg.SIGNALS_OUT_COLUMNS)
    events = real_pd.DataFrame({
        "code": ev_codes,
        "date": np.asarray(ev_dates, dtype="datetime64[us]"),
        "action": np.asarray(ev_actions, dtype=np.int64),
        "trend": np.asarray(ev_trends, dtype=np.int64),
        "signal": np.asarray(ev_signal, dtype=np.float64),
        "cutoff_date": np.asarray(ev_cutoffs, dtype="datetime64[us]"),
        "stretch_days": np.asarray(ev_days, dtype=np.int64),
        "side_share": np.asarray(ev_share, dtype=np.float64),
    })
    events["sec_type"] = np.int64(sec_type_code)
    events["signal_type"] = np.int64(cfg.SIGNAL_TYPE_CUSTOM)
    events["signal_sub_type"] = np.int64(sub_type_code)
    events["signal_reference"] = float(signal_reference)
    events["confidence"] = np.asarray(ev_conf, dtype=np.int64)
    return events[cfg.SIGNALS_OUT_COLUMNS]


def side_evidence(
    ev_codes: list[str],
    ev_actions: list[int],
    ev_dates: list,
    ev_blend: list[float],
    ev_blend_ok: list[bool],
) -> dict[tuple[str, int], SideEvidence]:
    """The per-(code, action) POOLED informational digest: n /
    dir_ave_pct / hit_rate over the sign-aligned forward blend of
    ALL the side's fires whose full 20d future is realized (+ the
    newest measured fire's date) — one digest per rule row (the
    rules stamp both context axes the constant pooled 4; the
    fires' own trend rides the events only). Sell-side stats are
    sign-aligned like the signal tier's (positive = the sell was
    right — exit timing)."""
    out: dict[tuple[str, int], SideEvidence] = {}
    for code in dict.fromkeys(ev_codes):
        for action_code in (cfg.ACTION_BUY, cfg.ACTION_SELL):
            sel = [i for i, (c, a) in enumerate(zip(ev_codes, ev_actions))
                   if c == code and a == action_code]
            if not sel:
                continue
            # the measured fires: blend_ok AND a FINITE blend — a
            # degenerate close (0.0-priced BSE rows outside the
            # important scope) makes fwd/close - 1 NaN/inf, and a NaN
            # mean would ride dir_ave_pct into the rule_params JSONB,
            # whose parser rejects the json.dumps literal NaN token
            # (the 2026-12-12 stock-scope rules-write failure)
            ok = [i for i in sel
                  if ev_blend_ok[i] and np.isfinite(ev_blend[i])]
            sign = 1.0 if action_code == cfg.ACTION_BUY else -1.0
            through = None
            if ok:
                through = max(np.datetime_as_string(
                    ev_dates[i], unit="D") for i in ok)
            out[(code, action_code)] = SideEvidence(
                n=len(ok),
                dir_ave_pct=(round(sign * float(np.mean(
                    [ev_blend[i] for i in ok])) * 100, 4)
                             if ok else None),
                hit_rate=(round(float(np.mean(
                    [sign * ev_blend[i] > 0 for i in ok])), 4)
                    if ok else None),
                through=through,
            )
    return out


# ---------------------------------------------------------------------------
# rule 1 — open_close_gap (sub_type 6600)
# ---------------------------------------------------------------------------

class OpenCloseGapRule(CustomRule):
    """The open_close_gap rule (signal_sub_type 6600) — computes the
    fired events + the per-(code, action) evidence over the fetched
    open/close frame. Holds the rule constants; ``compute`` is the one
    entry point."""

    sub_type_code = cfg.SUB_TYPE_OPEN_CLOSE_GAP
    rule_entry = cfg.RULE_ENTRY
    # the confidence ladder (MFE20 basis 2026-12-13; the stretch-length
    # tiers since 2026-12-12): the stretch definition is unchanged — the
    # 2026-12-13 rule study only added the trigger-day DROP conditions
    # (the signed blend edge is thin — the fade of a >= 5-day
    # directional-gap stretch is about the drift; that record rides the
    # tier's edge_bp on the rule row)
    conf_kind = "open_close_gap"
    conf_tiers = {cfg.ACTION_BUY: LEN_TIERS, cfg.ACTION_SELL: LEN_TIERS}
    conf_factors = {
        "len_tier_edges": cfg.LEN_TIER_EDGES,
        "close_pos_max": cfg.TRIG_CLOSE_POS_MAX,
        "turnover_max": cfg.TRIG_TURNOVER_MAX,
        "turnover_mean_window": float(cfg.TURNOVER_MEAN_WINDOW),
        "turnover_mean_min_periods": float(cfg.TURNOVER_MEAN_MIN_PERIODS),
    }

    def __init__(
        self,
        sec_type_code: int,
        gap_bar: float = cfg.GAP_BAR,
        gap_std_window: int = cfg.GAP_STD_WINDOW,
        gap_std_min_periods: int = cfg.GAP_STD_MIN_PERIODS,
        displacement_bar: float = cfg.DISPLACEMENT_BAR,
        displacement_alt_bar: float = cfg.DISPLACEMENT_ALT_BAR,
        displacement_alt_days: int = cfg.DISPLACEMENT_ALT_DAYS,
        stretch_min_days: int = cfg.STRETCH_MIN_DAYS,
        stretch_majority: float = cfg.STRETCH_MAJORITY,
        stretch_max_days: int = cfg.STRETCH_MAX_DAYS,
        close_pos_max: float = cfg.TRIG_CLOSE_POS_MAX,
        turnover_max: float = cfg.TRIG_TURNOVER_MAX,
        turnover_mean_window: int = cfg.TURNOVER_MEAN_WINDOW,
        turnover_mean_min_periods: int = cfg.TURNOVER_MEAN_MIN_PERIODS,
    ) -> None:
        self.sec_type_code = int(sec_type_code)
        self.sec_type = _SEC_TYPE_WORD[self.sec_type_code]
        self.gap_bar = gap_bar
        self.gap_std_window = gap_std_window
        self.gap_std_min_periods = gap_std_min_periods
        self.displacement_bar = displacement_bar
        self.displacement_alt_bar = displacement_alt_bar
        self.displacement_alt_days = displacement_alt_days
        self.stretch_min_days = stretch_min_days
        self.stretch_majority = stretch_majority
        self.stretch_max_days = stretch_max_days
        # the trigger-day DROP conditions (the 2026-12-13 rule study)
        self.close_pos_max = float(close_pos_max)
        self.turnover_max = float(turnover_max)
        self.turnover_mean_window = int(turnover_mean_window)
        self.turnover_mean_min_periods = int(turnover_mean_min_periods)
        # the walk-back grid's column budget: window lengths
        # MIN..MAX (one column each)
        self._grid_cols = stretch_max_days - stretch_min_days + 1

    # -- the compute ---------------------------------------------------------

    def compute(self, frame: pd.DataFrame) -> tuple[pd.DataFrame,
                                                    dict[tuple[str, int],
                                                         SideEvidence]]:
        """The rule over the fetched [code, date, open, close] frame.

        Returns (events, evidence): ``events`` — the fired rows in the
        SIGNALS_OUT_COLUMNS shape (one row per trigger: the small-gap
        day closing a qualifying, displacement-containing stretch, with
        its fire-day trend / cutoff_date / stretch_days / side_share);
        ``evidence`` — the per-(code, action_code) POOLED informational
        digest for the rules rows (both context axes stamp the constant
        pooled 4 at the rules step)."""
        if frame.empty:
            return frame, {}

        work = self._prepare_frame(frame)
        n = len(work)
        # ---- the host boundary (documented in the module docstring):
        # unwrap ONCE, walk back per code on the 2D grid, materialize
        # through the REAL ctor at exit.
        codes_arr = host_array(work["code"])
        dates_arr = host_array(work["date"])
        trend_arr = host_array(work["trend"])
        gap_sig = host_array(work["gap_sig"])
        d_cum = host_array(work["d_cum"])
        u_cum = host_array(work["u_cum"])
        big125_cum = host_array(work["b125_cum"])
        big10_cum = host_array(work["b10_cum"])
        small = host_array(work["small"])
        blend = host_array(work["blend"])
        blend_ok = host_array(work["blend_ok"])
        # the TRIGGER-DAY conditions (the 2026-12-13 rule study) — DROP
        # semantics: the episode's FIRST quiet day decides, a failing
        # one emits nothing (re-timing it to the episode's next quiet
        # day adds the measured bad later quiet days). A NaN reading —
        # a one-price day's close position, a missing turnover — is no
        # reading and never drops
        close_pos = host_array(work["close_pos"])
        amt_ratio = host_array(work["amt_ratio"])
        with np.errstate(invalid="ignore"):
            trig_ok = {
                cfg.ACTION_BUY: ~(close_pos >= self.close_pos_max),
                cfg.ACTION_SELL: ~(amt_ratio >= self.turnover_max),
            }

        starts = np.flatnonzero(
            np.r_[True, codes_arr[1:] != codes_arr[:-1]])
        ev_codes: list[str] = []
        ev_dates: list[np.ndarray] = []
        ev_actions: list[int] = []
        ev_trends: list[int] = []
        ev_signal: list[float] = []
        ev_cutoffs: list[np.ndarray] = []
        ev_days: list[int] = []
        ev_share: list[float] = []
        ev_blend: list[float] = []
        ev_blend_ok: list[bool] = []

        for i, start in enumerate(starts):
            end = int(starts[i + 1]) if i + 1 < len(starts) else n
            n_i = end - start
            if n_i < self.stretch_min_days:
                continue
            code = str(codes_arr[start])
            sm_i = small[start:end]
            for action_code, cum in (
                (cfg.ACTION_BUY, d_cum[start:end]),
                (cfg.ACTION_SELL, u_cum[start:end]),
            ):
                fires, cutoffs, days, shares = self._side_walk_back(
                    cum, big125_cum[start:end], big10_cum[start:end],
                    sm_i, n_i)
                if not fires:
                    continue
                for j, t in enumerate(fires):
                    if not trig_ok[action_code][start + t]:
                        continue  # the episode's first quiet day failed
                                   # its trigger-day condition: no fire
                    ev_codes.append(code)
                    ev_dates.append(dates_arr[start + t])
                    ev_actions.append(action_code)
                    ev_trends.append(int(trend_arr[start + t]))
                    ev_signal.append(float(gap_sig[start + t]))
                    ev_cutoffs.append(dates_arr[start + cutoffs[j]])
                    ev_days.append(int(days[j]))
                    ev_share.append(float(shares[j]))
                    ev_blend.append(float(blend[start + t]))
                    ev_blend_ok.append(bool(blend_ok[start + t]))

        # the confidence: each fire's measured edge by its stretch-
        # length tier (both sides ride the same vocabulary)
        ev_conf = self.conf_bp_mixed(
            np.asarray(ev_actions, dtype=np.int64),
            len_tier_codes(np.asarray(ev_days, dtype=np.float64)))
        events = materialize_gap_events(
            ev_codes, ev_dates, ev_actions, ev_trends, ev_signal,
            ev_cutoffs, ev_days, ev_share,
            self.sec_type_code, self.sub_type_code, self.gap_bar,
            ev_conf)
        evidence = side_evidence(
            ev_codes, ev_actions, ev_dates, ev_blend, ev_blend_ok)
        return events, evidence

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        return (
            "BUY on the quiet day (gap < "
            f"{self.gap_bar}σ on both gauges — the larger of "
            "open-to-close and close-to-close, each in its own "
            f"trailing {self.gap_std_window}-row σ) closing a "
            f">={self.stretch_min_days}-day ≥"
            f"{self.stretch_majority:.0%} down-gap stretch with a "
            f"displacement (>={self.displacement_bar}σ ×1 or "
            f">={self.displacement_alt_bar}σ "
            f"×{self.displacement_alt_days}) — SELL the mirror on "
            "up-gap days."
        )

    def build_params(self, gate: GateDigest, ev: SideEvidence,
                     action_code: int) -> OpenCloseGapParams:
        """The row's constant definition + evidence + the side's
        confidence ladder."""
        return OpenCloseGapParams(
            gap_bar=self.gap_bar,
            gap_std_window=self.gap_std_window,
            gap_std_min_periods=self.gap_std_min_periods,
            displacement_bar=self.displacement_bar,
            displacement_alt_bar=self.displacement_alt_bar,
            displacement_alt_days=self.displacement_alt_days,
            stretch_min_days=self.stretch_min_days,
            stretch_majority=self.stretch_majority,
            stretch_max_days=self.stretch_max_days,
            close_pos_max=self.close_pos_max,
            turnover_max=self.turnover_max,
            turnover_mean_window=self.turnover_mean_window,
            turnover_mean_min_periods=self.turnover_mean_min_periods,
            confidence=self.confidence_spec(action_code),
            condition=self.condition_text(),
            gate=gate,
            performance=ev,
        )

    # -- whole-frame grouped phases (GPU) ------------------------------------

    def _prepare_frame(self, frame: pd.DataFrame) -> pd.DataFrame:
        """The shared gap prep (``prepare_gap_frame``) + this rule's
        semantics-day columns: the down/up/displacement day masks, the
        cumulative counts and the quiet trigger-day mask."""
        work = prepare_gap_frame(
            frame, self.gap_std_window, self.gap_std_min_periods)
        gap_day = work["gap_sig"]
        sigma = work["sigma"]
        close_sigma = work["close_sigma"]
        prev_close = work["close_shift"]
        # the day classes (NaN σ comparisons -> False)
        down_day = ((work["open"] - work["close"]) > self.gap_bar * sigma) \
            | ((prev_close - work["close"]) > self.gap_bar * close_sigma)
        up_day = ((work["close"] - work["open"]) > self.gap_bar * sigma) \
            | ((work["close"] - prev_close) > self.gap_bar * close_sigma)
        work["small"] = gap_day < self.gap_bar        # the quiet trigger
        big125 = gap_day > self.displacement_bar      # either gauge > 1.25σ
        big10 = gap_day > self.displacement_alt_bar   # either gauge > 1σ
        # bool x numeric is banned — cast the flags before the cumsums
        work["d_flag"] = down_day.astype("float64")
        work["u_flag"] = up_day.astype("float64")
        work["b125_flag"] = big125.astype("float64")
        work["b10_flag"] = big10.astype("float64")
        work["d_cum"] = work.groupby("code", sort=False)["d_flag"].cumsum()
        work["u_cum"] = work.groupby("code", sort=False)["u_flag"].cumsum()
        work["b125_cum"] = work.groupby("code", sort=False)["b125_flag"].cumsum()
        work["b10_cum"] = work.groupby("code", sort=False)["b10_flag"].cumsum()
        return work

    # -- the host boundary: the stretch walk-back -----------------------------

    def _side_walk_back(
        self, cum: np.ndarray, big125_cum: np.ndarray, big10_cum: np.ndarray,
        small: np.ndarray, n: int,
    ) -> tuple[list[int], list[int], np.ndarray, np.ndarray]:
        """ONE side's stretch walk-back over one code's rows (host
        numpy — the sanctioned boundary; see the module docstring).

        ``cum`` is the side's cumulative directional-gap-day count,
        ``big125_cum`` / ``big10_cum`` the cumulative displacement-day
        counts (gap > 1.25σ / > 1σ, either gauge), ``small`` the quiet
        trigger-day mask. Returns (fires, cutoffs, days, shares): the
        trigger row indices (relative to the code slice — one per
        stretch episode, the FIRST quiet day inside it), their cutoff
        indices (the stretch's first day), window lengths and side
        shares. A stretch qualifies only when it CONTAINS a
        displacement — >= 1 day beyond DISPLACEMENT_BAR or >=
        DISPLACEMENT_ALT_DAYS days beyond DISPLACEMENT_ALT_BAR — a
        share-qualifying quiet drift with no real move fires
        nothing."""
        lengths = np.arange(self._grid_cols) + self.stretch_min_days
        t_idx = np.arange(n)
        # prev[T, k] = cum[T - L_k] where the window reaches back past
        # the code start (a window starting at row 0 has no predecessor)
        prev = np.zeros((n, len(lengths)))
        for k, length in enumerate(lengths):
            if length < n:
                prev[length:, k] = cum[:n - length]
        valid = t_idx[:, None] >= (lengths[None, :] - 1)  # s = T-L+1 >= 0
        qual = valid & ((cum[:, None] - prev)
                        >= self.stretch_majority * lengths[None, :])
        stretch_cond = qual[:, 0]  # the STRETCH_MIN_DAYS minimum holds
        if not stretch_cond.any():
            return [], [], np.array([]), np.array([])

        # the cutoff: extend backward while qualifying — stop at the
        # first failing k (>= 1); no failure within the grid -> the cap
        # (or the code start) is the cutoff
        fail = valid & ~qual
        fail_any = fail.any(axis=1)
        k_fail = fail.argmax(axis=1)
        last_valid_k = np.where(
            valid.any(axis=1),
            len(lengths) - 1 - valid[:, ::-1].argmax(axis=1), 0)
        # s(k) = T - (MIN + k) + 1 = T - MIN + 1 - k
        base_s = t_idx - self.stretch_min_days + 1
        cutoff_idx = np.where(
            fail_any & stretch_cond,
            base_s - np.maximum(k_fail - 1, 0),
            base_s - last_valid_k,
        ).astype(np.int64)
        np.clip(cutoff_idx, 0, None, out=cutoff_idx)

        stretch_days = t_idx - cutoff_idx + 1
        prev_cum = np.where(cutoff_idx > 0, cum[np.maximum(cutoff_idx - 1, 0)],
                            0.0)
        side_share = (cum - prev_cum) / stretch_days
        # the displacement requirement: the qualifying stretch [cutoff, T]
        # must contain >= 1 day beyond DISPLACEMENT_BAR OR >=
        # DISPLACEMENT_ALT_DAYS days beyond DISPLACEMENT_ALT_BAR
        prev125 = np.where(cutoff_idx > 0,
                           big125_cum[np.maximum(cutoff_idx - 1, 0)], 0.0)
        prev10 = np.where(cutoff_idx > 0,
                          big10_cum[np.maximum(cutoff_idx - 1, 0)], 0.0)
        has_disp = ((big125_cum - prev125) >= 1.0) \
            | ((big10_cum - prev10) >= float(self.displacement_alt_days))
        stretch_cond = qual[:, 0] & has_disp

        # one fire per stretch episode: the FIRST small day inside each
        # run of consecutive qualifying days (the episode re-arms only
        # after the stretch condition resets)
        ep_start = stretch_cond & ~np.r_[False, stretch_cond[:-1]]
        ep_id = np.cumsum(ep_start)
        fire_rows = np.flatnonzero(small & stretch_cond)
        if not len(fire_rows):
            return [], [], np.array([]), np.array([])
        prev_ep = np.r_[-1, ep_id[fire_rows[:-1]]]
        fires = fire_rows[ep_id[fire_rows] != prev_ep]
        cutoffs = [int(cutoff_idx[t]) for t in fires]
        return (list(int(t) for t in fires), cutoffs,
                stretch_days[fires], side_share[fires])


# ---------------------------------------------------------------------------
# the shared ema6 slope/run phases (the ema6 rules: 6601 + 6603)
# ---------------------------------------------------------------------------

def _attach_ema6_slope_runs(work: pd.DataFrame,
                            ema_span: int) -> pd.DataFrame:
    """The EMA6 slope machinery the ema6 rules read (whole-frame
    grouped GPU ops; the gap rule reads the runs, the deacceleration
    rule the slope + the within-code positions): the PRECOMPUTED ``ema6``
    column the fetch LEFT
    JOINed from stats.*_tech_stats (2026-12-12, user-directed "there
    is existing EMA6 in analysis so do not duplicate calculation" —
    READ, never recomputed here; span 6, the recursive EMA whose
    recent days carry exponentially heavier weight), its one-row
    slope, and the consecutive same-sign run lengths ending at each
    row — rising (``_run_u``) and falling (``_run_d``) — each SHIFTED
    one row so a trigger reads its PREV stretch (the run ending the
    day BEFORE the trigger day; the trigger day's own slope stays
    free). Adds ``_slope`` (the raw slope, NaN warm-up head + NaN join
    misses) and ``_prev_run_u`` / ``_prev_run_d`` (float, the head's
    missing shift reads 0).

    A breaking row seeds its within-code position and the grouped
    cummax carries it forward — the run length ending at T is T minus
    the last breaking position (0 at a breaking row; slope == 0 breaks
    BOTH runs sign-strictly; a NULL ema6 (a tech_stats join miss)
    breaks them too through the fillna(0.0), so no trigger invents on
    an unbuilt row; and the first ``ema_span`` rows' slope is masked
    NaN — the warm-up head convention, keeping no run across the code
    start)."""
    # the one-row slope of the READ column (a join-miss NULL propagates
    # and later reads as a run break)
    grouped_shift(work, "code", f"ema{ema_span}", periods=1,
                  out_names=["_ma_prev"])
    work["_slope"] = work[f"ema{ema_span}"] - work["_ma_prev"]
    # the warm-up head: slope NaN through the span-th row (0-based
    # code_pos < span) — every NaN slope breaks both runs
    code_pos = work.groupby("code", sort=False).cumcount()
    work["_slope"] = work["_slope"].where(
        code_pos >= float(ema_span))
    slope_f = work["_slope"].fillna(0.0)  # head + join misses = break
    # within-code position (the fetch's (code, date) ASC contract
    # makes the codes contiguous — a host arange once, in)
    work["_pos"] = np.arange(len(work), dtype=np.int64)
    # the consecutive same-sign-slope runs: a breaking row seeds its
    # position, the grouped cummax carries it forward — the run
    # length ending at T is T minus the last breaking position (0
    # at a breaking row; slope == 0 breaks BOTH runs, sign-strictly)
    work["_bad_u"] = (slope_f <= 0).astype("float64")
    work["_lb_u"] = np.where(work["_bad_u"] == 1.0, work["_pos"],
                             -1.0).astype("float64")
    work["_lb_u"] = work.groupby("code", sort=False)["_lb_u"].cummax()
    work["_run_u"] = work["_pos"] - work["_lb_u"]
    grouped_shift(work, "code", "_run_u", periods=1,
                  out_names=["_prev_run_u"])
    work["_bad_d"] = (slope_f >= 0).astype("float64")
    work["_lb_d"] = np.where(work["_bad_d"] == 1.0, work["_pos"],
                             -1.0).astype("float64")
    work["_lb_d"] = work.groupby("code", sort=False)["_lb_d"].cummax()
    work["_run_d"] = work["_pos"] - work["_lb_d"]
    grouped_shift(work, "code", "_run_d", periods=1,
                  out_names=["_prev_run_d"])
    return work


def _attach_slope_strength(
    work: pd.DataFrame,
    ema_col: str = "ema6",
    slope_sig_window: int = cfg.SLOPE_SIG_WINDOW,
    slope_sig_min_periods: int = cfg.SLOPE_SIG_MIN_PERIODS,
    stretch_max_days: int = cfg.STRETCH_SLOPE_MAX_DAYS,
) -> pd.DataFrame:
    """The EMA6-slope STRENGTH machinery the deacceleration rule's
    trigger adjustments + confidence tiers read (2026-12-12; whole-frame
    grouped GPU ops — runs AFTER ``_attach_ema6_slope_runs`` and reads
    its ``_slope`` / ``_prev_run_a`` / ``_prev_run_b``):

    * ``_ema_mv5`` / ``_ema_mv10`` — the 5- / 10-day EMA6 move, % of
      close (EMA6 vs its k-rows-ago value = the SUMMED daily slope —
      "the recent movement" over 5d or more);
    * ``_slope_sig`` — the slope's own trailing ``slope_sig_window``-row
      std (min ``slope_sig_min_periods``), SHIFTED one row (the σ-gauge
      convention: the row's own slope never enters its own sigma) — the
      steepness gauge;
    * ``_stretch_slope_a`` / ``_stretch_slope_b`` — the MEAN daily slope
      over the last <= ``stretch_max_days`` days of the above- (a) /
      below- (b) average prev stretch ending the day BEFORE the row —
      the stretch's own steepness and the yardstick of the fractional
      turn. A CAPPED window: ``k = min(prev_run, stretch_max_days)``,
      mean = (cum[t-1] − cum[t-1-k]) / k, assembled from SHIFTED
      CUMULATIVE SUMS of the slope — no variable-length gather (the
      cudf-dtypes boundary rule; the study's full-run mean and this
      capped twin measure the same ladders). NaN where the prev run is
      shorter than the deacceleration minimum.
    """
    close = work["close"]
    for k in (5, 10):
        grouped_shift(work, "code", ema_col, periods=k,
                      out_names=[f"_ema_lag{k}"])
        work[f"_ema_mv{k}"] = (work[ema_col] - work[f"_ema_lag{k}"]) \
            / close * 100.0
    work["_slope_sig_raw"] = grouped_rolling_agg(
        work, "code", "_slope", slope_sig_window,
        min_periods=slope_sig_min_periods, agg="std", ddof=0)
    grouped_shift(work, "code", "_slope_sig_raw", periods=1,
                  out_names=["_slope_sig"])
    # the cumulative slope (a NaN slope — warm-up head / join miss —
    # reads 0 and never counts); whole-frame pandas only (no np.where /
    # ufunc on a proxied Series — the cudf-dtypes rule)
    work["_slope_cum0"] = work["_slope"].fillna(0.0)
    work["_slope_cum"] = work.groupby(
        "code", sort=False)["_slope_cum0"].cumsum()
    grouped_shift(work, "code", "_slope_cum", periods=1,
                  out_names=["_cum_prev"])
    for k in range(2, stretch_max_days + 1):
        grouped_shift(work, "code", "_slope_cum", periods=k + 1,
                      out_names=[f"_cum_m{k}"])
    cap = float(stretch_max_days)
    for side in ("a", "b"):
        run = work[f"_prev_run_{side}"].fillna(0.0)
        k = run.clip(upper=cap)
        start = work["_cum_m2"]
        for j in range(3, stretch_max_days + 1):
            start = work[f"_cum_m{j}"].where(k == float(j), start)
        mean = (work["_cum_prev"] - start) / k.where(k > 0.0, 1.0)
        work[f"_stretch_slope_{side}"] = mean.where(run >= 2.0)
    return work


# ---------------------------------------------------------------------------
# rule 2 — ema6_slope_gap (sub_type 6601, 2026-12-11 as ma5_slope_gap)
# ---------------------------------------------------------------------------

class Ema6SlopeGapRule(CustomRule):
    """The ema6_slope_gap rule (signal_sub_type 6601) — the narrow-gap
    fade of a consistent EMA6 trend stretch: SELL a narrow-gap day
    (< EMA6_GAP_BAR) after a >= EMA6_SLOPE_STRETCH_DAYS-day consistent
    rising-EMA6-slope stretch, BUY the falling-EMA6 mirror. One fire
    per stretch episode (the first narrow-gap day inside each
    consecutive qualifying run). The whole compute is GPU (the shared
    ``prepare_gap_frame`` + the slope/run phases below — the EMA6
    itself is the READ tech_stats column); the host boundary is only
    the fired rows' positional gather (the module docstring)."""

    sub_type_code = cfg.SUB_TYPE_EMA6_SLOPE_GAP
    rule_entry = cfg.RULE_ENTRY_EMA6
    # the confidence ladder (MFE20 basis 2026-12-13; the stretch-length
    # tiers since 2026-12-12): the 2026-12-13 rule study added the
    # trigger-day DROP conditions (the constants ride the factors); the
    # rule's FADE direction stays measured out — every SELL tier's
    # signed blend edge reads negative, and the longer / steeper the
    # rising stretch the more it CONTINUES — that record rides the
    # tier's edge_bp on the rule row, nothing is suppressed; the MFE
    # confidence reads +192..+737, the buys RISING with the stretch.
    conf_kind = "ema6_slope_gap"
    conf_tiers = {cfg.ACTION_BUY: LEN_TIERS, cfg.ACTION_SELL: LEN_TIERS}
    conf_factors = {
        "len_tier_edges": cfg.LEN_TIER_EDGES,
        "close_pos_max": cfg.TRIG_CLOSE_POS_MAX,
        "turnover_max": cfg.TRIG_TURNOVER_MAX,
        "turnover_mean_window": float(cfg.TURNOVER_MEAN_WINDOW),
        "turnover_mean_min_periods": float(cfg.TURNOVER_MEAN_MIN_PERIODS),
    }

    def __init__(
        self,
        sec_type_code: int,
        gap_bar: float = cfg.EMA6_GAP_BAR,
        gap_std_window: int = cfg.GAP_STD_WINDOW,
        gap_std_min_periods: int = cfg.GAP_STD_MIN_PERIODS,
        ema_span: int = cfg.EMA6_SPAN,
        slope_stretch_days: int = cfg.EMA6_SLOPE_STRETCH_DAYS,
        close_pos_max: float = cfg.TRIG_CLOSE_POS_MAX,
        turnover_max: float = cfg.TRIG_TURNOVER_MAX,
        turnover_mean_window: int = cfg.TURNOVER_MEAN_WINDOW,
        turnover_mean_min_periods: int = cfg.TURNOVER_MEAN_MIN_PERIODS,
    ) -> None:
        self.sec_type_code = int(sec_type_code)
        self.sec_type = _SEC_TYPE_WORD[self.sec_type_code]
        self.gap_bar = gap_bar
        self.gap_std_window = gap_std_window
        self.gap_std_min_periods = gap_std_min_periods
        self.ema_span = ema_span
        self.slope_stretch_days = slope_stretch_days
        # the trigger-day DROP conditions (the 2026-12-13 rule study)
        self.close_pos_max = float(close_pos_max)
        self.turnover_max = float(turnover_max)
        self.turnover_mean_window = int(turnover_mean_window)
        self.turnover_mean_min_periods = int(turnover_mean_min_periods)

    # -- the compute ---------------------------------------------------------

    def compute(self, frame: pd.DataFrame) -> tuple[pd.DataFrame,
                                                    dict[tuple[str, int],
                                                         SideEvidence]]:
        """The rule over the fetched [code, date, open, close] frame —
        (events, evidence) in the SIGNALS_OUT_COLUMNS / SideEvidence
        shapes (the module docstring carries the full semantics)."""
        if frame.empty:
            return frame, {}

        work = self._prepare_frame(frame)
        # ---- the host boundary (documented in the module docstring):
        # a flat positional gather of the fired rows, materialized
        # through the REAL ctor at exit.
        fire = host_array(work["fire"])
        sell_h = host_array(work["sell_stretch"])
        prev_run_u = host_array(work["prev_run_u"])
        prev_run_d = host_array(work["prev_run_d"])
        codes_arr = host_array(work["code"])
        dates_arr = host_array(work["date"])
        trend_arr = host_array(work["trend"])
        gap_sig = host_array(work["gap_sig"])
        blend = host_array(work["blend"])
        blend_ok = host_array(work["blend_ok"])

        sel = np.flatnonzero(fire)
        ev_codes: list[str] = []
        ev_dates: list[np.ndarray] = []
        ev_actions: list[int] = []
        ev_trends: list[int] = []
        ev_signal: list[float] = []
        ev_cutoffs: list[np.ndarray] = []
        ev_days: list[int] = []
        ev_share: list[float] = []
        ev_blend: list[float] = []
        ev_blend_ok: list[bool] = []
        for t in sel:
            if bool(sell_h[t]):
                action_code = cfg.ACTION_SELL
                run = int(prev_run_u[t])
            else:
                action_code = cfg.ACTION_BUY
                run = int(prev_run_d[t])
            ev_codes.append(str(codes_arr[t]))
            ev_dates.append(dates_arr[t])
            ev_actions.append(action_code)
            ev_trends.append(int(trend_arr[t]))
            ev_signal.append(float(gap_sig[t]))
            # the stretch's first day: the run ending at t-1 with
            # length `run` covers the consistent-slope days t-run..t-1
            ev_cutoffs.append(dates_arr[t - run])
            ev_days.append(run)
            ev_share.append(1.0)  # consistent by construction
            ev_blend.append(float(blend[t]))
            ev_blend_ok.append(bool(blend_ok[t]))

        # the confidence: each fire's measured edge by its stretch-
        # length tier (both sides ride the same vocabulary)
        ev_conf = self.conf_bp_mixed(
            np.asarray(ev_actions, dtype=np.int64),
            len_tier_codes(np.asarray(ev_days, dtype=np.float64)))
        events = materialize_gap_events(
            ev_codes, ev_dates, ev_actions, ev_trends, ev_signal,
            ev_cutoffs, ev_days, ev_share,
            self.sec_type_code, self.sub_type_code, self.gap_bar,
            ev_conf)
        evidence = side_evidence(
            ev_codes, ev_actions, ev_dates, ev_blend, ev_blend_ok)
        return events, evidence

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        return (
            "SELL on the narrow-gap day (gap < "
            f"{self.gap_bar}σ, both gauges quiet) after a ≥"
            f"{self.slope_stretch_days}-day consistent-rising-EMA6-slope "
            "stretch (every daily slope > 0, ending t−1) — BUY the "
            "mirror after a falling one."
        )

    def build_params(self, gate: GateDigest, ev: SideEvidence,
                     action_code: int) -> Ema6SlopeGapParams:
        """The row's constant definition + evidence + the side's
        confidence ladder."""
        return Ema6SlopeGapParams(
            gap_bar=self.gap_bar,
            gap_std_window=self.gap_std_window,
            gap_std_min_periods=self.gap_std_min_periods,
            ema_span=self.ema_span,
            ma_kind="ema",
            slope_stretch_days=self.slope_stretch_days,
            close_pos_max=self.close_pos_max,
            turnover_max=self.turnover_max,
            turnover_mean_window=self.turnover_mean_window,
            turnover_mean_min_periods=self.turnover_mean_min_periods,
            confidence=self.confidence_spec(action_code),
            condition=self.condition_text(),
            gate=gate,
            performance=ev,
        )

    # -- whole-frame grouped phases (GPU) ------------------------------------

    def _prepare_frame(self, frame: pd.DataFrame) -> pd.DataFrame:
        """The shared gap prep (``prepare_gap_frame``) + the shared
        ema6 slope/run phases (``_attach_ema6_slope_runs``) + this
        rule's trigger-day columns: the PREV-stretch masks (the >=
        EMA6_SLOPE_STRETCH_DAYS runs), the narrow-gap trigger mask and
        the episode-first fire mask — whole-frame grouped ops only."""
        work = prepare_gap_frame(
            frame, self.gap_std_window, self.gap_std_min_periods)
        work = _attach_ema6_slope_runs(work, self.ema_span)
        prev_run_u = work["_prev_run_u"].fillna(0.0)
        sell_stretch = prev_run_u >= float(self.slope_stretch_days)
        prev_run_d = work["_prev_run_d"].fillna(0.0)
        buy_stretch = prev_run_d >= float(self.slope_stretch_days)
        # the narrow-gap trigger day (the shared gap gauge — NaN
        # sigma propagates False)
        narrow = (work["gap_sig"] < self.gap_bar).fillna(False)
        # the qualifying runs (the stretch condition, either side) and
        # the episode-first fire: the FIRST narrow-gap day inside each
        # run of consecutive qualifying days (the open_close_gap
        # episode convention — the episode re-arms after the stretch
        # resets)
        qual = (sell_stretch.fillna(False)
                | buy_stretch.fillna(False))
        work["_qf"] = qual.astype("float64")
        grouped_shift(work, "code", "_qf", periods=1,
                      out_names=["_qprev"])
        ep_start = qual & (work["_qprev"].fillna(0.0) != 1.0)
        work["_epf"] = ep_start.astype("float64")
        work["_ep_id"] = work.groupby("code", sort=False)["_epf"].cumsum()
        fire_cand = qual & narrow
        work["_ff"] = fire_cand.astype("float64")
        grouped_shift(work, "code", "_ff", periods=1,
                      out_names=["_fprev"])
        grouped_shift(work, "code", "_ep_id", periods=1,
                      out_names=["_ep_prev"])
        fire = fire_cand & ~(
            (work["_fprev"].fillna(0.0) == 1.0)
            & (work["_ep_prev"].fillna(-1.0) == work["_ep_id"]))
        # the TRIGGER-DAY conditions (the 2026-12-13 rule study) — DROP
        # semantics: the episode's FIRST narrow day decides, a failing
        # one emits nothing (re-timing it to the next narrow day adds the
        # measured bad later narrow days). The BUY day must not close in
        # the top of its range, the SELL day's turnover must stay under
        # its bar; a NaN reading — a one-price day's close position, a
        # missing turnover — is no reading and never drops
        fire = fire & ~(
            (buy_stretch.fillna(False)
             & (work["close_pos"] >= self.close_pos_max).fillna(False))
            | (sell_stretch.fillna(False)
               & (work["amt_ratio"] >= self.turnover_max).fillna(False))
        ).fillna(False)
        # the boundary's reads (pure-bool masks — the fillna(False)
        # guarantee before any comparison chain)
        work["fire"] = fire.fillna(False)
        work["sell_stretch"] = sell_stretch.fillna(False)
        work["prev_run_u"] = prev_run_u
        work["prev_run_d"] = prev_run_d
        return work


# ---------------------------------------------------------------------------
# the 1-skip tolerant prev stretch (the deacceleration rule, 2026-12-13)
# ---------------------------------------------------------------------------

def _tolerant_stretch(
    work: pd.DataFrame, run_col: str, min_days: int, skip_days: int,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """The PREV stretch under the SKIP tolerance — (qualifies, span,
    conforming) per row: whole-frame grouped shifts of the strict run
    ending at each row (``run_col``), no scan (cudf-dtypes). r_k = that
    run ending at T-k. With ``min_days`` = 2 and ONE skipped day:
      r1 >= 2             the strict stretch itself (span = r1);
      r1 == 1, r3 >= 1    one conforming day, the skipped day at T-2,
                          then the strict run ending at T-3 (span 2+r3);
      r1 == 0, r2 >= 2    the skipped day at T-1, then the strict run
                          ending at T-2 (span 1+r2).
    The SPAN counts every row from the stretch's first conforming day to
    T-1 (the skipped day included), CONFORMING its conforming days (the
    event's side_share = conforming / span); all three read 0 / False
    where nothing qualifies. ``skip_days`` 0 = the strict consecutive
    run; only 0 and 1 are defined (a wider tolerance is not this closed
    form) — and the skip form is the 2-day minimum's."""
    if skip_days not in (0, 1):
        raise ValueError(
            f"skip_days must be 0 or 1 (the closed form's tolerance), "
            f"got {skip_days!r}")
    tag = run_col.lstrip("_")
    grouped_shift(work, "code", run_col, periods=1,
                  out_names=[f"_r1_{tag}"])
    r1 = work[f"_r1_{tag}"].fillna(0.0)
    strict = r1 >= float(min_days)
    if skip_days == 0:
        span = r1.where(strict, 0.0)
        return strict, span, span
    if int(min_days) != 2:
        raise ValueError(
            "the 1-skip tolerant stretch is defined for a 2-day "
            f"stretch minimum, got {min_days!r}")
    grouped_shift(work, "code", run_col, periods=2,
                  out_names=[f"_r2_{tag}"])
    grouped_shift(work, "code", run_col, periods=3,
                  out_names=[f"_r3_{tag}"])
    r2 = work[f"_r2_{tag}"].fillna(0.0)
    r3 = work[f"_r3_{tag}"].fillna(0.0)
    mid = (r1 == 1.0) & (r3 >= 1.0)       # the skip at T-2
    lead = (r1 == 0.0) & (r2 >= 2.0)      # the skip at T-1
    span = r1.where(strict, (2.0 + r3).where(mid, (1.0 + r2).where(lead, 0.0)))
    conforming = r1.where(
        strict, (1.0 + r3).where(mid, r2.where(lead, 0.0)))
    return strict | mid | lead, span, conforming


# ---------------------------------------------------------------------------
# the deacceleration rule's confidence vocabulary (2026-12-12) — tier
# code -> (name, condition) per action; the numbers ride
# config.CONF_BP["ema6_slope_deacceleration"]
# ---------------------------------------------------------------------------

def _deacc_tiers() -> dict[int, dict[int, tuple[str, str]]]:
    """The deacceleration rule's ladder vocabulary, composed from the
    config constants so the stored conditions never drift from them."""
    d0, d1 = cfg.DEACC_BUY_DROP_BANDS_PCT
    young, ext = cfg.DEACC_SELL_YOUNG_BAR_PCT, cfg.DEACC_SELL_EXT_BAR_PCT
    buy: dict[int, tuple[str, str]] = {}
    for band, (lo, hi) in enumerate(((cfg.DEACC_BUY_DROP_MIN_PCT, d0),
                                     (d0, d1), (d1, None))):
        word = ("mild", "deep", "crash")[band]
        span = (f"-{lo:g}..-{hi:g}%" if hi is not None
                else f"-{lo:g}% or deeper")
        for turn, (tword, tcond) in enumerate(
                (("partial", "below"), ("full", "at least"))):
            buy[band * 2 + turn] = (
                f"{word} drop · {tword} turn",
                f"the 5-day EMA6 move is {span} and the trigger day's "
                f"slope change against the stretch is {tcond} the "
                "stretch's own mean slope")
    # the SELL ladder is an ORDERED 4-class ladder (weak -> strong), not
    # a context x turn grid: the study found the turn's strength only
    # discriminates inside the YOUNG climb and the SPIKE, and the
    # established climb's ordinary rollover carries no turn split — so
    # the classes merge to established (any turn) < partial turn (spike
    # or young) < young full < steep-spike full
    z = cfg.DEACC_SPIKE_SLOPE_Z
    full = ("at least the stretch's own mean slope over its last "
            f"<= {cfg.STRETCH_SLOPE_MAX_DAYS} days")
    partial = ("below the stretch's own mean slope over its last "
               f"<= {cfg.STRETCH_SLOPE_MAX_DAYS} days")
    sell: dict[int, tuple[str, str]] = {
        0: ("established rollover",
            f"the 10-day EMA6 move is {young:g}..{ext:g}% and the climb "
            f"is not a spike (its stretch's mean slope < {z:g}σ of its "
            "own trailing sigma), whatever the turn"),
        1: ("partial turn",
            f"the trigger day's slope change against the climb is {partial} "
            f"(a spike of >= {z:g}σ, or a young climb whose 10-day EMA6 "
            f"move is < {young:g}%)"),
        2: ("young climb · full turn",
            f"the 10-day EMA6 move is < {young:g}% and the trigger day's "
            f"slope change against the climb is {full}"),
        3: ("steep spike · full turn",
            f"the climb is a vertical SPIKE (its stretch's mean slope "
            f">= {z:g}σ of its own trailing sigma, a 10-day EMA6 move >= "
            f"{young:g}%) and the trigger day's slope change against the "
            f"climb is {full} — a steep prior slope rolling over fast"),
    }
    return {cfg.ACTION_BUY: buy, cfg.ACTION_SELL: sell}


# ---------------------------------------------------------------------------
# rule 3 — ema6_slope_deacceleration (sub_type 6603, 2026-12-12 as the
# SELL-ONLY ema6_slope_drop; renamed + the BUY mirror the same day; the
# TRIGGER ADJUSTMENTS + the CONFIDENCE TIERS the same day)
# ---------------------------------------------------------------------------

class Ema6SlopeDeaccelerationRule(CustomRule):
    """The ema6_slope_deacceleration rule (signal_sub_type 6603,
    2026-12-12 as the SELL-ONLY ema6_slope_drop; RENAMED + TWO-SIDED
    the same day, user-directed "rename EMA6 Slope Drop to EMA6 Slope
    Deacceleration, then mirror Sell ... to implement for Buy as
    well") — the big-gap day on a stretch whose slope is
    DEACCELERATING. The SELL side: after a >=
    EMA6_DEACC_AVG_STRETCH_DAYS-day ABOVE-AVERAGE-EMA6-slope PREV
    stretch (the last consecutive days whose slope sat HIGHER than its
    own trailing EMA6_DEACC_AVG_WINDOW-row mean — shifted one row, the
    day's own slope never enters its own average — ending the day
    BEFORE the trigger; the trigger day's own slope is free), the day
    whose gap reading (the larger of its two σ gauges — the SAME shared
    gauge the gap rules read) goes BEYOND EMA6_DEACC_GAP_BAR (1.0σ)
    AND whose curvature has TURNED NEGATIVE (the 2026-12-12 curvature
    guard, user-directed "do not sell if curve is accelerating, or
    almost unchange, i.e., curvature changes signs": the slope's own
    one-row change below −EMA6_DEACC_MIN_CURV_PCT % of close — the
    climb is rolling over, not still accelerating or flat) fires a
    SELL — the rollover-confirmed big day (exit timing;
    DIRECTION-NEUTRAL). The BUY MIRROR: the same big-gap day whose
    curvature turned POSITIVE beyond the noise floor after a
    BELOW-AVERAGE run (the slope BELOW its own trailing average) — the
    decline's deacceleration (the fall's own rate turning up).

    THE TRIGGER ADJUSTMENTS (2026-12-12 study, user-directed "study
    the rule semantic and make adjustment"; config carries the
    constants + the measured record):
      BUY  fires only after a REAL recent decline — the 5-day EMA6
           move <= −DEACC_BUY_DROP_MIN_PCT (the turn must happen in a
           decline that actually dropped);
      SELL does not fire on the rollover of an EXTENDED rally — the
           10-day EMA6 move >= DEACC_SELL_EXT_BAR_PCT — unless the
           climb is a vertical SPIKE (its stretch's mean slope >=
           DEACC_SPIKE_SLOPE_Z in its own trailing sigma).

    THE 2026-12-13 RULE STUDY (user-directed "study improvements such as
    for curvature, ok to add 1 skip day as tolerance, or there is
    observed large close to close drop/rise ... keep roughly the same
    num of signals within 20%"; the module docstring carries the
    measured table):
      the 1-SKIP TOLERANT stretch (EMA6_DEACC_SKIP_DAYS,
           ``_tolerant_stretch``) — the prev stretch may wrap ONE
           non-conforming day (a pause in the run); both sides read it
           as their stretch precondition, its span as the event's
           cutoff / length and its conforming share as side_share. The
           strength features (the fractional turn, the spike) keep
           reading the STRICT stretch;
      SELL  the big day must ALSO move beyond EMA6_DEACC_SELL_CC_BAR
           close-to-close (a big open-to-close body alone is no
           rollover); the turn stays on the trigger day;
      BUY   the turn may sit EMA6_DEACC_BUY_TURN_LAG row(s) before the
           big day too — over a STRICT prev stretch only (the
           day-before turn over a PAUSED stretch measured -38bp, so a
           tolerant stretch needs the turn ON the trigger day); the
           10-day EMA6 move must be <= -DEACC_BUY_DROP10_MIN_PCT; the
           trigger day must NOT close in the top (1 -
           DEACC_BUY_CLOSE_POS_MAX) of its range.

    THE CONFIDENCE TIERS (MFE20 basis, 2026-12-13): the BUY ladder =
    the 5-day drop band (mild / deep / crash) x the turn (PARTIAL /
    FULL — the day's slope change against the stretch below / at least
    the stretch's own mean slope: the FRACTIONAL TURN, the curvature's
    strength); the SELL ladder = an ORDERED 4-class ladder —
    established rollover (a 2..4% climb, not a spike; any turn) <
    partial turn (a spike or a young climb) < young climb · full turn <
    steep spike · full turn (the steep prior slope rolling over fast —
    the study's strongest sell class on the blend edge; the MFE
    reading peaks at partial-turn / established on etf / stock). Every
    qualifying day fires (fired as defined — a second
    big day inside the same above/below-average run fires again; no
    episode dedup); the sides CANNOT both fire on one day (an
    above-average prev run and a below-average prev run are mutually
    exclusive). The whole compute is GPU (the shared
    ``prepare_gap_frame`` + ``_attach_ema6_slope_runs`` +
    ``_attach_slope_strength`` — the EMA6 itself is the READ
    tech_stats column; the above/below-average runs and the curvature
    are the rule's own whole-frame passes); the host boundary is only
    the fired rows' positional gather (the module docstring). The
    recorded signal is the trigger day's gap in σ units vs reference =
    the bar — the excess is POSITIVE on every fire (rules 1/2 fire
    under theirs)."""

    sub_type_code = cfg.SUB_TYPE_EMA6_SLOPE_DEACCELERATION
    rule_entry = cfg.RULE_ENTRY_EMA6_DEACCELERATION
    conf_kind = "ema6_slope_deacceleration"
    conf_tiers = _deacc_tiers()
    conf_factors = {
        "buy_drop_min_pct": cfg.DEACC_BUY_DROP_MIN_PCT,
        "buy_drop_bands_pct": tuple(cfg.DEACC_BUY_DROP_BANDS_PCT),
        "sell_young_bar_pct": cfg.DEACC_SELL_YOUNG_BAR_PCT,
        "sell_ext_bar_pct": cfg.DEACC_SELL_EXT_BAR_PCT,
        "spike_slope_z": cfg.DEACC_SPIKE_SLOPE_Z,
        "stretch_slope_max_days": float(cfg.STRETCH_SLOPE_MAX_DAYS),
        "slope_sig_window": float(cfg.SLOPE_SIG_WINDOW),
        "slope_sig_min_periods": float(cfg.SLOPE_SIG_MIN_PERIODS),
        # the 2026-12-13 rule study's conditions
        "skip_days": float(cfg.EMA6_DEACC_SKIP_DAYS),
        "sell_cc_bar": cfg.EMA6_DEACC_SELL_CC_BAR,
        "buy_turn_lag": float(cfg.EMA6_DEACC_BUY_TURN_LAG),
        "buy_drop10_min_pct": cfg.DEACC_BUY_DROP10_MIN_PCT,
        "buy_close_pos_max": cfg.DEACC_BUY_CLOSE_POS_MAX,
    }

    def __init__(
        self,
        sec_type_code: int,
        gap_bar: float = cfg.EMA6_DEACC_GAP_BAR,
        gap_std_window: int = cfg.GAP_STD_WINDOW,
        gap_std_min_periods: int = cfg.GAP_STD_MIN_PERIODS,
        ema_span: int = cfg.EMA6_SPAN,
        slope_avg_window: int = cfg.EMA6_DEACC_AVG_WINDOW,
        slope_avg_min_periods: int = cfg.EMA6_DEACC_AVG_MIN_PERIODS,
        slope_avg_stretch_days: int = cfg.EMA6_DEACC_AVG_STRETCH_DAYS,
        min_curv_pct: float = cfg.EMA6_DEACC_MIN_CURV_PCT,
        buy_drop_min_pct: float = cfg.DEACC_BUY_DROP_MIN_PCT,
        buy_drop_bands_pct: tuple[float, float] = cfg.DEACC_BUY_DROP_BANDS_PCT,
        sell_young_bar_pct: float = cfg.DEACC_SELL_YOUNG_BAR_PCT,
        sell_ext_bar_pct: float = cfg.DEACC_SELL_EXT_BAR_PCT,
        spike_slope_z: float = cfg.DEACC_SPIKE_SLOPE_Z,
        slope_sig_window: int = cfg.SLOPE_SIG_WINDOW,
        slope_sig_min_periods: int = cfg.SLOPE_SIG_MIN_PERIODS,
        stretch_slope_max_days: int = cfg.STRETCH_SLOPE_MAX_DAYS,
        skip_days: int = cfg.EMA6_DEACC_SKIP_DAYS,
        sell_cc_bar: float = cfg.EMA6_DEACC_SELL_CC_BAR,
        buy_turn_lag: int = cfg.EMA6_DEACC_BUY_TURN_LAG,
        buy_drop10_min_pct: float = cfg.DEACC_BUY_DROP10_MIN_PCT,
        buy_close_pos_max: float = cfg.DEACC_BUY_CLOSE_POS_MAX,
    ) -> None:
        self.sec_type_code = int(sec_type_code)
        self.sec_type = _SEC_TYPE_WORD[self.sec_type_code]
        self.gap_bar = gap_bar
        self.gap_std_window = gap_std_window
        self.gap_std_min_periods = gap_std_min_periods
        self.ema_span = ema_span
        self.slope_avg_window = slope_avg_window
        self.slope_avg_min_periods = slope_avg_min_periods
        self.slope_avg_stretch_days = slope_avg_stretch_days
        self.min_curv_pct = min_curv_pct
        self.buy_drop_min_pct = float(buy_drop_min_pct)
        self.buy_drop_bands_pct = (float(buy_drop_bands_pct[0]),
                                   float(buy_drop_bands_pct[1]))
        self.sell_young_bar_pct = float(sell_young_bar_pct)
        self.sell_ext_bar_pct = float(sell_ext_bar_pct)
        self.spike_slope_z = float(spike_slope_z)
        self.slope_sig_window = int(slope_sig_window)
        self.slope_sig_min_periods = int(slope_sig_min_periods)
        self.stretch_slope_max_days = int(stretch_slope_max_days)
        # the 2026-12-13 rule study's conditions (validated here — the
        # tolerant stretch is a closed form for 0 / 1 skipped day over
        # the 2-day minimum, and the turn lag is 0 / 1 row)
        self.skip_days = int(skip_days)
        if self.skip_days not in (0, 1):
            raise ValueError("skip_days must be 0 or 1, got "
                             f"{skip_days!r}")
        self.sell_cc_bar = float(sell_cc_bar)
        self.buy_turn_lag = int(buy_turn_lag)
        if self.buy_turn_lag not in (0, 1):
            raise ValueError("buy_turn_lag must be 0 or 1, got "
                             f"{buy_turn_lag!r}")
        self.buy_drop10_min_pct = float(buy_drop10_min_pct)
        self.buy_close_pos_max = float(buy_close_pos_max)

    # -- the compute ---------------------------------------------------------

    def compute(self, frame: pd.DataFrame) -> tuple[pd.DataFrame,
                                                    dict[tuple[str, int],
                                                         SideEvidence]]:
        """The rule over the fetched [code, date, open, close] frame —
        (events, evidence) in the SIGNALS_OUT_COLUMNS / SideEvidence
        shapes (the module docstring carries the full semantics)."""
        if frame.empty:
            return frame, {}

        work = self._prepare_frame(frame)
        # ---- the host boundary (documented in the module docstring):
        # a flat positional gather of the fired rows, materialized
        # through the REAL ctor at exit.
        fire = host_array(work["fire"])
        sell_h = host_array(work["sell_fire"])
        # the stretch's span + conforming days (the strict run when the
        # skip tolerance is off — then conforming == span, share 1.0)
        span_a = host_array(work["span_a"])
        span_b = host_array(work["span_b"])
        conform_a = host_array(work["conform_a"])
        conform_b = host_array(work["conform_b"])
        tier_h = host_array(work["tier"])
        codes_arr = host_array(work["code"])
        dates_arr = host_array(work["date"])
        trend_arr = host_array(work["trend"])
        gap_sig = host_array(work["gap_sig"])
        blend = host_array(work["blend"])
        blend_ok = host_array(work["blend_ok"])

        sel = np.flatnonzero(fire)
        ev_codes: list[str] = []
        ev_dates: list[np.ndarray] = []
        ev_actions: list[int] = []
        ev_trends: list[int] = []
        ev_signal: list[float] = []
        ev_cutoffs: list[np.ndarray] = []
        ev_days: list[int] = []
        ev_share: list[float] = []
        ev_blend: list[float] = []
        ev_blend_ok: list[bool] = []
        for t in sel:
            sell = bool(sell_h[t])
            action_code = cfg.ACTION_SELL if sell else cfg.ACTION_BUY
            run = int(span_a[t]) if sell else int(span_b[t])
            conform = int(conform_a[t]) if sell else int(conform_b[t])
            ev_codes.append(str(codes_arr[t]))
            ev_dates.append(dates_arr[t])
            ev_actions.append(action_code)
            ev_trends.append(int(trend_arr[t]))
            ev_signal.append(float(gap_sig[t]))
            # the stretch's first day: the span ending at t-1 with
            # length `run` covers the rows t-run..t-1 (the skipped day
            # of a tolerant stretch included; run >= the stretch
            # minimum — never 0)
            ev_cutoffs.append(dates_arr[t - run])
            ev_days.append(run)
            # the stretch's above/below-average-day share — 1.0 on a
            # strict stretch, below it when a day was skipped
            ev_share.append(float(conform) / float(run))
            ev_blend.append(float(blend[t]))
            ev_blend_ok.append(bool(blend_ok[t]))

        ev_conf = self.conf_bp_mixed(
            np.asarray(ev_actions, dtype=np.int64), tier_h[sel])
        events = materialize_gap_events(
            ev_codes, ev_dates, ev_actions, ev_trends, ev_signal,
            ev_cutoffs, ev_days, ev_share,
            self.sec_type_code, self.sub_type_code, self.gap_bar,
            ev_conf)
        evidence = side_evidence(
            ev_codes, ev_actions, ev_dates, ev_blend, ev_blend_ok)
        return events, evidence

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        return (
            "SELL the big-gap day (gap > "
            f"{self.gap_bar}σ) that rolls over a ≥"
            f"{self.slope_avg_stretch_days}-day above-average-EMA6-slope "
            "climb (curvature turned against the stretch) — BUY the "
            "mirror when a below-average decline deaccelerates."
        )

    def build_params(self, gate: GateDigest, ev: SideEvidence,
                     action_code: int) -> Ema6SlopeDeaccelerationParams:
        """The row's constant definition + evidence + the side's
        confidence ladder."""
        return Ema6SlopeDeaccelerationParams(
            gap_bar=self.gap_bar,
            gap_std_window=self.gap_std_window,
            gap_std_min_periods=self.gap_std_min_periods,
            ema_span=self.ema_span,
            ma_kind="ema",
            slope_avg_window=self.slope_avg_window,
            slope_avg_min_periods=self.slope_avg_min_periods,
            slope_avg_stretch_days=self.slope_avg_stretch_days,
            min_curv_pct=self.min_curv_pct,
            buy_drop_min_pct=self.buy_drop_min_pct,
            buy_drop_bands_pct=self.buy_drop_bands_pct,
            sell_young_bar_pct=self.sell_young_bar_pct,
            sell_ext_bar_pct=self.sell_ext_bar_pct,
            spike_slope_z=self.spike_slope_z,
            slope_sig_window=self.slope_sig_window,
            slope_sig_min_periods=self.slope_sig_min_periods,
            stretch_slope_max_days=self.stretch_slope_max_days,
            skip_days=self.skip_days,
            sell_cc_bar=self.sell_cc_bar,
            buy_turn_lag=self.buy_turn_lag,
            buy_drop10_min_pct=self.buy_drop10_min_pct,
            buy_close_pos_max=self.buy_close_pos_max,
            confidence=self.confidence_spec(action_code),
            condition=self.condition_text(),
            gate=gate,
            performance=ev,
        )

    # -- whole-frame grouped phases (GPU) ------------------------------------

    def _prepare_frame(self, frame: pd.DataFrame) -> pd.DataFrame:
        """The shared gap prep (``prepare_gap_frame``) + the shared
        ema6 slope/run phases (``_attach_ema6_slope_runs`` — this rule
        reads the slope + the within-code positions from it) + this
        rule's own ABOVE/BELOW-AVERAGE runs: the slope's trailing
        EMA6_DEACC_AVG_WINDOW-row mean (shifted 1 — no look-ahead), the
        above-average flag and the below-average flag with their
        consecutive-run lengths (the same seed-and-grouped-cummax
        convention) + the CURVATURE (the slope's own one-row change —
        the EMA6 curve's acceleration, normalized % of close with the
        retired turn rule's convention) — then the strength machinery
        (``_attach_slope_strength``: the 5-/10-day EMA6 move, the
        slope's sigma, the stretch's mean slope) and the TWO-SIDED
        trigger + tier mask:
          the SELL fires the (1-skip tolerant) PREV >=
          EMA6_DEACC_AVG_STRETCH_DAYS above-average run + the big-gap
          day that ALSO moves beyond the close-to-close bar + the
          curvature turned NEGATIVE beyond the noise floor, UNLESS the
          10-day EMA6 move is >= the EXTENDED-rally bar and the climb
          is not a SPIKE (stretch mean slope >= the spike z) — the
          extended rally's ordinary rollover continues up (the
          2026-12-12 study's one robust sell loser); the BUY fires the
          below-average run + the big-gap day + the curvature turned
          POSITIVE (on the trigger day over any stretch, or on the row
          before over a STRICT one), only when the 5- AND 10-day EMA6
          moves cleared their drop floors and the day did not close in
          the top of its range (the turn must happen in a decline that
          actually dropped). The strength features (the fractional
          turn, the spike) read the STRICT stretch only. The tier is
          the side's ladder class (the class docstring's vocabulary).
        whole-frame grouped ops only (every qualifying day fires; no
        episode dedup; the sides cannot both fire — the two prev runs
        are mutually exclusive). The big-gap reading
        must be FINITE: a code whose trailing σ gauge is exactly 0 (a
        perfectly flat trailing window — a money-market ETF quoting
        one price) makes |move| / 0 degenerate (inf, or 0/0 NaN) — an
        undefined σ is no bar (the warm-up convention), so such a day
        triggers nothing and never records an inf signal (the
        full-universe rebuild's NotNullViolation — ETF 150083's
        flat-window day recording signal inf, which the NUMERIC COPY
        writes as NULL — was exactly this corner, fixed 2026-12-12).
        The gap rules' own < bar masks can never fire on an inf/NaN
        reading, so the shared gauge stays untouched."""
        work = prepare_gap_frame(
            frame, self.gap_std_window, self.gap_std_min_periods)
        work = _attach_ema6_slope_runs(work, self.ema_span)
        # the slope's own trailing average — the mean of the PRIOR
        # window's slopes (shifted one row, the σ-gauge convention:
        # the day's own slope never enters its own average; NaN
        # slopes inside the window simply don't count toward
        # min_periods)
        work["_avg_raw"] = grouped_rolling_agg(
            work, "code", "_slope", self.slope_avg_window,
            min_periods=self.slope_avg_min_periods, agg="mean")
        grouped_shift(work, "code", "_avg_raw", periods=1,
                      out_names=["_slope_avg"])
        # the ABOVE-AVERAGE day: slope > its own trailing average; the
        # BELOW-AVERAGE day is its exact mirror (slope < average).
        # NaN slope (warm-up head / tech_stats join miss) or NaN
        # average reads False = a run break — no trigger invents on
        # an unbuilt row; slope == average is NEITHER above nor below
        # (both runs break there)
        above = (work["_slope"] > work["_slope_avg"]).fillna(False)
        work["_abf"] = above.astype("float64")
        below = (work["_slope"] < work["_slope_avg"]).fillna(False)
        work["_bbf"] = below.astype("float64")
        # the consecutive above/below-average runs: the shared run
        # convention (a breaking row seeds its within-code position —
        # ``_pos`` from the shared phase — and the grouped cummax
        # carries it forward; the run length ending at T is T minus
        # the last breaking position, 0 at a breaking row)
        work["_lb_a"] = np.where(work["_abf"] == 0.0, work["_pos"],
                                 -1.0).astype("float64")
        work["_lb_a"] = work.groupby("code", sort=False)["_lb_a"].cummax()
        work["_run_a"] = work["_pos"] - work["_lb_a"]
        grouped_shift(work, "code", "_run_a", periods=1,
                      out_names=["_prev_run_a"])
        prev_run_a = work["_prev_run_a"].fillna(0.0)
        work["_lb_b"] = np.where(work["_bbf"] == 0.0, work["_pos"],
                                 -1.0).astype("float64")
        work["_lb_b"] = work.groupby("code", sort=False)["_lb_b"].cummax()
        work["_run_b"] = work["_pos"] - work["_lb_b"]
        grouped_shift(work, "code", "_run_b", periods=1,
                      out_names=["_prev_run_b"])
        prev_run_b = work["_prev_run_b"].fillna(0.0)
        # the strength machinery (reads the slope + the two prev runs)
        work = _attach_slope_strength(
            work, f"ema{self.ema_span}", self.slope_sig_window,
            self.slope_sig_min_periods, self.stretch_slope_max_days)
        # the CURVATURE — the slope's own one-row change (the
        # slope-of-slope): the EMA6 curve accelerating (positive) /
        # almost unchanged (within noise) / rolling over (negative).
        # A NaN slope (warm-up head / join miss) propagates into the
        # reading and fills to 0 = "unchanged, no sign" (never fires);
        # the percent-of-close normalization is the retired turn
        # rule's (a degenerate 0.0-priced close divides by 0 — an
        # inf/NaN reading is no reading and never decides the mask)
        grouped_shift(work, "code", "_slope", periods=1,
                      out_names=["_slope_prev"])
        work["_curv_pct"] = (work["_slope"] - work["_slope_prev"]) \
            / work["close"] * 100.0
        curv_pct = work["_curv_pct"].fillna(0.0)
        finite_curv = np.isfinite(curv_pct)
        # the big-gap day, shared by both sides (NaN sigma propagates
        # False — the warm-up head fires nothing; a zero-sigma flat
        # window reads inf/NaN — no bar, no fire, no inf signal)
        big_gap = (
            (work["gap_sig"] > self.gap_bar)
            & np.isfinite(work["gap_sig"])
        ).fillna(False)
        # the curvature guard (2026-12-12, user-directed "do not sell
        # if curve is accelerating, or almost unchange, i.e.,
        # curvature changes signs"): the trigger day must be a REAL
        # deacceleration of its stretch's side — the slope's change
        # turned AGAINST the stretch beyond the noise floor
        sell_rollover = ((work["_curv_pct"] < -float(self.min_curv_pct))
                         & finite_curv).fillna(False)
        buy_lift = ((work["_curv_pct"] > float(self.min_curv_pct))
                    & finite_curv).fillna(False)
        # the TURN's strength — the FRACTIONAL TURN: the day's slope
        # change against its stretch (in % of close) vs the stretch's
        # OWN mean slope over its last <= STRETCH_SLOPE_MAX_DAYS days
        # (in the stretch's direction, % of close). A FULL turn = the
        # change is at least the stretch's mean slope; a stretch whose
        # mean slope does not point its own way (<= 0 — a degenerate
        # stretch) has no yardstick: partial
        close = work["close"]
        sell_again = -work["_curv_pct"]
        sell_stretch_pct = work["_stretch_slope_a"] / close * 100.0
        sell_full = ((sell_again >= sell_stretch_pct)
                     & (sell_stretch_pct > 0.0)).fillna(False)
        buy_again = work["_curv_pct"]
        buy_stretch_pct = -work["_stretch_slope_b"] / close * 100.0
        buy_full = ((buy_again >= buy_stretch_pct)
                    & (buy_stretch_pct > 0.0)).fillna(False)
        # the CONTEXT — "the recent movement 5d or more": the SELL's
        # 10-day EMA6 move (the rally's extension) + the stretch's
        # steepness in the slope's own sigma (the vertical spike); the
        # BUY's 5-day EMA6 move (the recent drop, positive = down)
        sell_ext = work["_ema_mv10"]
        sell_spike = ((work["_stretch_slope_a"] / work["_slope_sig"])
                      >= float(self.spike_slope_z)).fillna(False)
        buy_drop = -work["_ema_mv5"]
        d0, d1 = self.buy_drop_bands_pct
        # the tiers — each side's ladder class, as float flag arithmetic
        # on the whole frame (bool x numeric is banned — the flags are
        # cast first). SELL, the ordered 4-class ladder: s = a SPIKE
        # inside a climb whose 10-day move reached the young bar, y = a
        # YOUNG climb (move below it), f = the FULL turn (s and y are
        # mutually exclusive) -> 3 s.f | 2 y.f | 1 (1-f).(s+y) | 0 the
        # rest (the established rollover, any turn); BUY: the drop band
        # 0 | 1 (>= the mild floor) | 2 (>= the deep edge) x 2 + the
        # FULL turn (0..5). The classes partition each side's fires
        sell_sp = (sell_spike & (sell_ext >= self.sell_young_bar_pct)
                   .fillna(False)).astype("float64")
        sell_young = (sell_ext < self.sell_young_bar_pct) \
            .fillna(False).astype("float64")
        sell_f = sell_full.astype("float64")
        sell_tier = (3.0 * sell_sp * sell_f + 2.0 * sell_young * sell_f
                     + (1.0 - sell_f) * (sell_sp + sell_young))
        buy_mild = (buy_drop >= d0).fillna(False).astype("float64")
        buy_deep = (buy_drop >= d1).fillna(False).astype("float64")
        buy_tier = 2.0 * (buy_mild + buy_deep) \
            + buy_full.astype("float64")
        # THE 1-SKIP TOLERANT STRETCH (2026-12-13 rule study — the
        # user's "ok to add 1 skip day as tolerance"): the prev stretch
        # may wrap ONE non-conforming day. The spike / full-turn
        # strength above keeps reading the STRICT stretch
        # (``_stretch_slope_*`` is NaN where the strict prev run is
        # shorter than the minimum), so a tolerant-only fire is never
        # a spike and always a PARTIAL turn
        min_days = float(self.slope_avg_stretch_days)
        strict_b = prev_run_b >= min_days
        (work["tol_a"], work["span_a"],
         work["conform_a"]) = _tolerant_stretch(
            work, "_run_a", int(self.slope_avg_stretch_days),
            self.skip_days)
        (work["tol_b"], work["span_b"],
         work["conform_b"]) = _tolerant_stretch(
            work, "_run_b", int(self.slope_avg_stretch_days),
            self.skip_days)
        # the SELL's close-to-close bar (2026-12-13): the big day must
        # ALSO move beyond it CLOSE-TO-CLOSE — a big open-to-close body
        # alone is no rollover; a non-finite reading (a zero-σ flat
        # window) is no reading and never fires. Bar 0 = no condition
        if self.sell_cc_bar > 0.0:
            cc_sig = work["_close_gap"] / work["close_sigma"]
            cc_big = ((cc_sig > self.sell_cc_bar)
                      & np.isfinite(cc_sig)).fillna(False)
        else:
            cc_big = None
        # the BUY's DAY-BEFORE TURN (2026-12-13): the curvature may have
        # turned positive on the trigger day OR on the row before it —
        # the day-before turn over a STRICT prev stretch only (over a
        # paused one it measured -38bp); lag 0 = the trigger day only
        if self.buy_turn_lag > 0:
            grouped_shift(work, "code", "_curv_pct",
                          periods=int(self.buy_turn_lag),
                          out_names=["_curv_lag"])
            curv_lag = work["_curv_lag"].fillna(0.0)
            buy_lift_lag = ((work["_curv_lag"] > float(self.min_curv_pct))
                            & np.isfinite(curv_lag)).fillna(False)
        else:
            buy_lift_lag = None
        # the BUY's close-position bar (2026-12-13): a trigger day
        # closing in the top of its range does not fire; a NaN close
        # position (a one-price day / a missing bound) never drops
        high_close = (work["close_pos"]
                      >= self.buy_close_pos_max).fillna(False)
        # the triggers: the stretch + the big-gap day + the curvature
        # guard + the side's trigger adjustments
        sell_fire = (
            work["tol_a"]
            & big_gap
            & sell_rollover
            & ((sell_ext < self.sell_ext_bar_pct).fillna(False) | sell_spike)
        )
        if cc_big is not None:
            sell_fire = sell_fire & cc_big
        buy_turn = work["tol_b"] & buy_lift
        if buy_lift_lag is not None:
            buy_turn = buy_turn | (strict_b & buy_lift_lag)
        buy_fire = (
            buy_turn
            & big_gap
            & (buy_drop >= self.buy_drop_min_pct).fillna(False)
            & (-work["_ema_mv10"] >= self.buy_drop10_min_pct).fillna(False)
            & ~high_close
        )
        # the boundary's reads (pure-bool masks — the fillna(False)
        # guarantee before any comparison chain)
        work["fire"] = (sell_fire | buy_fire).fillna(False)
        work["sell_fire"] = sell_fire.fillna(False)
        work["buy_fire"] = buy_fire.fillna(False)
        work["tier"] = sell_tier.where(
            work["sell_fire"], buy_tier).astype("int64")
        work["prev_run_a"] = prev_run_a
        work["prev_run_b"] = prev_run_b
        # the study's reads (the re-measure harness + the diagnostics)
        work["buy_drop"] = buy_drop
        work["sell_ext"] = sell_ext
        work["sell_spike"] = sell_spike
        work["buy_full"] = buy_full
        work["sell_full"] = sell_full
        return work


# ---------------------------------------------------------------------------
# the NO-ACTION rules' shared machinery (sub types 6604-6609, 2026-12-13)
# ---------------------------------------------------------------------------

def _move_cap(sec_type: str, code: pd.Series):
    """The widest daily move the instrument's board allows, plus a
    rounding margin, per row — the EX-RIGHTS GUARD's cap
    (``config.NO_JUMP_MOVE_CAP``): a float for a single-limit
    instrument, a per-row Series for the stock boards, None =
    uncapped (an index has no daily limit)."""
    if sec_type == "stock":
        is_20 = code.str.startswith(cfg.NO_JUMP_STOCK_20_PREFIXES[0])
        for prefix in cfg.NO_JUMP_STOCK_20_PREFIXES[1:]:
            is_20 = is_20 | code.str.startswith(prefix)
        is_30 = code.str.startswith(cfg.NO_JUMP_STOCK_30_PREFIXES[0])
        for prefix in cfg.NO_JUMP_STOCK_30_PREFIXES[1:]:
            is_30 = is_30 | code.str.startswith(prefix)
        return np.where(is_20, cfg.NO_JUMP_MOVE_CAP["stock_20"],
                        np.where(is_30, cfg.NO_JUMP_MOVE_CAP["stock_30"],
                                 cfg.NO_JUMP_MOVE_CAP["stock"]))
    return cfg.NO_JUMP_MOVE_CAP.get(sec_type)


def _close_gauge(
    work: pd.DataFrame,
    sec_type: str,
    gap_std_window: int,
    gap_std_min_periods: int,
) -> pd.DataFrame:
    """The no-action rules' CLOSE gauge on a prepared frame: the
    EX-RIGHTS GUARD, then the σ reading (whole-frame grouped ops; the
    studies' caches replay it, so every reading measures the shipped
    gauge).

    The stock series the tier reads is UNADJUSTED
    (``stats.stock_adjustment`` is an empty table and the exchange's
    own adjusted prev_close rides ~1/3 of the rows), so a bonus-share /
    split ex-date reads as a close-to-close move NO traded day can
    produce — a fake jump (002594's 2025-07-29 10-for-30 ex-date read
    50.7σ on a +0.37% day) that also lifts the stock's own bar for the
    next two years (one −67% gap inside the trailing window lifts the σ
    several-fold — on the first population the σ it poisoned had been
    suppressing 371 real jump days). Such a move gets NO reading: the
    day is no jump day and its gap stays out of its trailing σ (a NaN
    gap drops out of the rolling std). The cap is the widest daily
    limit of the instrument's board; the ETF pair is already adjusted,
    so its cap only catches a missed split / 折算 event.
    Adds ``_nj_gap`` (the guarded |close − prev close|), ``_nj_sigma``
    (its shifted trailing std — the shared prep's construction: window
    / min periods / ddof / one-row shift) and ``_close_sig`` (the
    reading in σ units)."""
    gap = (work["close"] - work["close_shift"]).abs()
    cap = _move_cap(sec_type, work["code"])
    if cap is not None:
        ret = work["close"] / work["close_shift"] - 1.0
        impossible = (ret.abs() > cap) & np.isfinite(ret)
        gap = gap.where(~impossible)
    work["_nj_gap"] = gap
    work["_nj_sigma_raw"] = grouped_rolling_agg(
        work, "code", "_nj_gap", gap_std_window,
        min_periods=gap_std_min_periods, agg="std", ddof=0)
    grouped_shift(work, "code", "_nj_sigma_raw", periods=1,
                  out_names=["_nj_sigma"])
    work["_close_sig"] = work["_nj_gap"] / work["_nj_sigma"]
    return work


def _attach_prev_position(work: pd.DataFrame, mask_col: str,
                          pos_col: str, prev_col: str) -> None:
    """Each row's PREVIOUS position (its row index in the frame) of the
    code's own ``mask_col`` day — the seed-and-grouped-cummax convention:
    a marked row seeds its position, the grouped cummax carries it
    forward, one shift keeps the current day out; -1 = none earlier."""
    work[pos_col] = np.arange(len(work), dtype=np.int64)
    # a Series-native where-chain: np.where over frame columns returns a
    # host ndarray here (the 2026-12-13 etf pre-flight)
    work[pos_col] = work[pos_col].where(work[mask_col], -1.0).astype(
        "float64")
    work[pos_col] = work.groupby("code", sort=False)[pos_col].cummax()
    grouped_shift(work, "code", pos_col, periods=1, out_names=[prev_col])
    work[prev_col] = work[prev_col].fillna(-1.0)


class JumpDayState:
    """The shared JUMP-DAY state of ONE scope frame (2026-12-13) —
    prepared ONCE per frame object and read by every no-action rule of
    the scope (``no_jump`` + the one-sided rules): the shipped CLOSE
    gauge and its jump mask, the day's direction, the PRIOR-KNOWLEDGE
    readings (the earlier days' own EMA6 move, the day's turnover against
    its own normal, the ETF market breadth), each rule's own mask in
    REGISTRATION order (a jump day belongs to the FIRST rule that selects
    it — ``no_jump`` registers last and takes the direction-neutral
    remainder) and, in ONE host pass, every rule's fired rows + the
    per-code evidence.

    THE BREADTH IS A UNIVERSE READING: a full-universe run reads it off
    its own frame; a NARROWED etf run (``--code`` / ``--codes``) passes
    the universe frame as ``breadth_frame`` so a code recomputed on
    demand is exact by construction; with neither — or under
    ``config.NA_LONE_MIN_UNIVERSE`` codes present that date — the reading
    is NaN and the day stays under ``no_jump``.

    Compute layout (cudf-dtypes): every column is whole-frame grouped /
    elementwise compute; the host boundary is the fired rows' positional
    gather + the per-code evidence over the code blocks (the module
    docstring)."""

    def __init__(
        self,
        sec_type_code: int,
        gap_bar: float = cfg.NO_JUMP_BAR,
        gap_std_window: int = cfg.GAP_STD_WINDOW,
        gap_std_min_periods: int = cfg.GAP_STD_MIN_PERIODS,
        breadth_frame: pd.DataFrame | None = None,
    ) -> None:
        self.sec_type_code = int(sec_type_code)
        self.sec_type = _SEC_TYPE_WORD[self.sec_type_code]
        self.gap_bar = float(gap_bar)
        self.gap_std_window = int(gap_std_window)
        self.gap_std_min_periods = int(gap_std_min_periods)
        self.breadth_frame = breadth_frame
        self.rules: list[NoActionRule] = []
        self._frame_id: int | None = None
        self._work: pd.DataFrame | None = None
        self._host: dict[str, np.ndarray] = {}
        self._events: dict[str, pd.DataFrame] = {}
        self._evidence: dict[int, dict[tuple[str, int], SideEvidence]] = {}

    # -- registration + the frame ------------------------------------------

    def register(self, rule: "NoActionRule") -> None:
        """A no-action rule joins the state: its mask / previous-position
        columns are named here (the registration order is the jump-day
        precedence — the one-sided rules first, ``no_jump`` last)."""
        rule.mask_col = f"_na_{rule.mask_name}"
        rule.prev_col = (f"_na_prev_{rule.mask_name}" if rule.own_prev
                         else "prev_jpos")
        self.rules.append(rule)

    def gauge(self, frame: pd.DataFrame) -> pd.DataFrame:
        """The fetched frame with the CLOSE gauge, the jump mask and the
        day's signed close-to-close move (whole-frame grouped ops)."""
        work = prepare_gap_frame(
            frame, self.gap_std_window, self.gap_std_min_periods)
        _close_gauge(work, self.sec_type, self.gap_std_window,
                     self.gap_std_min_periods)
        close_sig = work["_close_sig"]
        work["jump"] = ((close_sig > self.gap_bar)
                        & np.isfinite(close_sig)).fillna(False)
        work["dz"] = work["close"] - work["close_shift"]
        return work

    def prepare(self, frame: pd.DataFrame) -> pd.DataFrame:
        """The scope frame with every no-action column — built once per
        frame object (the rules of one scope read the SAME prepared
        frame)."""
        if self._work is None or self._frame_id != id(frame):
            self._build(frame)
            self._frame_id = id(frame)
        return self._work

    def host(self, name: str) -> np.ndarray:
        """A prepared column as a HOST array (unwrapped once by the host
        pass — the rules' evidence loops read these, never a proxy)."""
        return self._host[name]

    def events(self, rule: "NoActionRule") -> pd.DataFrame:
        """The rule's fired rows (the host pass's materialized events)."""
        return self._events[rule.mask_col]

    def evidence(self) -> dict[int, dict[tuple[str, int], SideEvidence]]:
        """The per-(code, declined action) digest of every ONE-SIDED rule
        (``no_jump`` builds its own richer digest)."""
        return self._evidence

    def _build(self, frame: pd.DataFrame) -> None:
        work = self._attach_prior_knowledge(self.gauge(frame))
        _attach_prev_position(work, "jump", "_jpos", "prev_jpos")
        jump = work["jump"]
        taken = jump & False       # an all-False bool column, frame-aligned
        for rule in self.rules:
            sel = rule.select(work).fillna(False)
            if rule.on_jump_day:
                sel = (sel & jump) & ~taken
            work[rule.mask_col] = sel
            if rule.on_jump_day:
                taken = taken | sel
            else:
                _attach_prev_position(work, rule.mask_col,
                                      f"{rule.mask_col}_pos", rule.prev_col)
        self._work = work
        self._host_pass()

    def _attach_prior_knowledge(self, work: pd.DataFrame) -> pd.DataFrame:
        """The PRIOR-KNOWLEDGE readings (whole-frame grouped ops):
        ``prior_mv`` — the earlier days' own move, the READ EMA6 over the
        PRIOR ``NA_PRIOR_DAYS`` traded rows (the day excluded):
        (close[T-1] − EMA6[T-1-N]) / close[T-1] in % (NaN on a join
        miss = no reading); ``turnover_x`` — the day's amount over its
        own PRIOR ``NA_TURNOVER_WINDOW``-row mean (the day excluded, NaN
        under the min finite readings); ``px_vs_ema`` — the close vs its
        EMA6 in %; on etf ``jump_breadth`` — the share of the universe's
        codes jumping the SAME way that date."""
        grouped_shift(work, "code", "ema6", periods=cfg.NA_PRIOR_DAYS + 1,
                      out_names=["_ema6_prior"])
        prior_close = work["close_shift"]
        work["prior_mv"] = ((prior_close - work["_ema6_prior"])
                            / prior_close * 100.0)
        work["_amt_base_raw"] = grouped_rolling_agg(
            work, "code", "trading_amount", cfg.NA_TURNOVER_WINDOW,
            min_periods=cfg.NA_TURNOVER_MIN_PERIODS, agg="mean")
        grouped_shift(work, "code", "_amt_base_raw", periods=1,
                      out_names=["_amt_base"])
        work["turnover_x"] = work["trading_amount"] / work["_amt_base"]
        work["px_vs_ema"] = (work["close"] / work["ema6"] - 1.0) * 100.0
        if self.sec_type == "etf":
            work["_na_panic_dist"] = -work["px_vs_ema"]
            work = self._attach_breadth(work)
        return work

    def _attach_breadth(self, work: pd.DataFrame) -> pd.DataFrame:
        """(etf) ``jump_breadth`` — per date, the share of the codes
        PRESENT that jump the same way as the row: counted over the
        universe (this frame in a full-universe run, else the
        ``breadth_frame`` put through the same gauge), joined back on the
        date and NaN where under ``NA_LONE_MIN_UNIVERSE`` codes are
        present (no reading). The join re-sorts the frame to the
        (code, date) order the code blocks rely on."""
        src = (work if self.breadth_frame is None
               else self.gauge(self.breadth_frame))
        counts = src[["date"]].copy()
        counts["_na_up"] = (src["jump"] & (src["dz"] > 0.0)).astype(
            "float64")
        counts["_na_dn"] = (src["jump"] & (src["dz"] < 0.0)).astype(
            "float64")
        counts["_na_all"] = 1.0
        counts = counts.groupby("date", sort=False, as_index=False)[
            ["_na_up", "_na_dn", "_na_all"]].sum()
        work = work.merge(counts, on="date", how="left")
        work = work.sort_values(["code", "date"], ignore_index=True)
        # the row's jump direction picks its share (up or down) — a
        # Series-native where-chain (np.where over frame columns returns
        # a host ndarray here)
        share = (work["_na_up"] / work["_na_all"]).where(
            work["dz"] > 0.0, work["_na_dn"] / work["_na_all"])
        readable = ((work["_na_all"] >= cfg.NA_LONE_MIN_UNIVERSE)
                    & work["jump"])
        work["jump_breadth"] = share.where(readable)
        return work

    # -- the ONE host pass ---------------------------------------------------

    def _host_pass(self) -> None:
        """Unwrap the prepared columns ONCE, then per rule its fired rows
        (a flat positional gather — the approved host pattern) and, over
        the code blocks, the one-sided rules' per-(code, declined action)
        digest (the structural loop is over the code groups)."""
        work = self._work
        names = ["code", "date", "trend", "_close_sig", "jump", "dz",
                 "blend", "blend_ok"]
        for rule in self.rules:
            names += [rule.mask_col, rule.prev_col, rule.value_col]
        self._host = {name: host_array(work[name])
                      for name in dict.fromkeys(names)}
        self._events = {rule.mask_col: self._emit(rule)
                        for rule in self.rules}
        self._evidence = self._evidence_pass()

    def _emit(self, rule: "NoActionRule") -> pd.DataFrame:
        """The rule's fired rows — one per marked day per declared side,
        at the fixed negative confidence, with the spacing since the
        row's previous marked position (``prev_jpos`` = the code's
        previous JUMP day for the jump-day rules; its own previous marked
        day for a rule that keeps its own spacing): the traded rows
        since it, their marked-day density (two consecutive marked days
        are the only ones of their window, so 2 / rows since; 1.0 at a
        code's first) and the recorded signal (the day's close reading in
        σ units against the jump bar — or the rule's own value against
        its own bar; the excess is POSITIVE on every fire)."""
        h = self._host
        codes_arr = h["code"]
        dates_arr = h["date"]
        fires = np.flatnonzero(h[rule.mask_col])
        prev = h[rule.prev_col][fires]
        has_prev = prev >= 0.0
        spans = np.where(has_prev, fires - prev + 1.0, 1.0).astype(
            np.int64)
        cutoffs = np.where(
            has_prev, dates_arr[np.maximum(prev, 0.0).astype(np.int64)],
            dates_arr[fires])
        shares = np.where(has_prev, 2.0 / spans, 1.0)
        ev_conf = np.full(len(fires), rule.confidence_bp, dtype=np.int64)
        values = h[rule.value_col][fires]
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        streams = [
            materialize_gap_events(
                [str(c) for c in codes_arr[fires]], dates_arr[fires],
                [int(action_code)] * len(fires),
                [int(t) for t in h["trend"][fires]],
                [float(v) for v in values],
                cutoffs, [int(s) for s in spans], [float(s) for s in shares],
                self.sec_type_code, int(rule.sub_type_code),
                float(rule.signal_reference), ev_conf)
            for action_code in rule.sides]
        return (real_pd.concat(streams, ignore_index=True)
                if len(streams) > 1 else streams[0])

    def _evidence_pass(
        self,
    ) -> dict[int, dict[tuple[str, int], SideEvidence]]:
        """The ONE-SIDED rules' informational digest per (code, declined
        action): the DECLINED action's sign-aligned forward blend over
        the code's marked days whose full 20d future is realized —
        positive = acting paid there."""
        h = self._host
        codes_arr = h["code"]
        dates_arr = h["date"]
        n = len(codes_arr)
        measured = h["blend_ok"] & np.isfinite(h["blend"])
        change = np.r_[True, codes_arr[1:] != codes_arr[:-1]]
        starts = np.flatnonzero(change)
        ends = np.r_[starts[1:], n]
        out: dict[int, dict[tuple[str, int], SideEvidence]] = {
            int(rule.sub_type_code): {} for rule in self.rules}
        for i, start in enumerate(starts):
            end = int(ends[i])
            code = str(codes_arr[start])
            m_all = measured[start:end]
            b = h["blend"][start:end]
            for rule in self.rules:
                if not rule.one_sided:
                    continue
                sel = h[rule.mask_col][start:end] & m_all
                k = int(sel.sum())
                if k == 0:
                    continue
                sign = (1.0 if rule.declined_action == cfg.ACTION_BUY
                        else -1.0)
                aligned = sign * b[sel]
                action = int(rule.declined_action)
                out[int(rule.sub_type_code)][(code, action)] = SideEvidence(
                    n=k,
                    dir_ave_pct=round(float(aligned.mean()) * 100, 4),
                    hit_rate=round(float((aligned > 0).mean()), 4),
                    through=np.datetime_as_string(
                        dates_arr[start:end][sel].max(), unit="D"))
        return out


class NoActionRule(CustomRule):
    """The base of the tier's NO-ACTION rules (2026-12-13): every rule of
    a scope shares ONE ``JumpDayState`` and registers with it at
    construction — the class-first contract behind the state: ``select``
    is the rule's own day mask (whole-frame, on the prepared columns), a
    jump-day rule's mask is intersected with the jump days not yet taken
    by an earlier-registered rule, and the state materializes the fired
    rows + the per-code evidence for all of them in one host pass. A fire
    is a fixed NEGATIVE confidence: advice AGAINST the action on the row's
    ``action`` column, never the inverse action (the signal tier's
    no-action contract)."""

    mask_name: str = ""            # the sub type label — names the columns
    on_jump_day: bool = True       # the rule partitions the jump days ...
    own_prev: bool = False         # ... and shares their spacing
    value_col: str = "_close_sig"  # the recorded signal's source column
    one_sided: bool = True         # one declined action (no_jump: both)

    def __init__(self, sec_type_code: int,
                 state: JumpDayState | None = None,
                 confidence_bp: int = cfg.NO_JUMP_CONF_BP) -> None:
        self.sec_type_code = int(sec_type_code)
        self.sec_type = _SEC_TYPE_WORD[self.sec_type_code]
        self.state = (state if state is not None
                      else JumpDayState(self.sec_type_code))
        self.confidence_bp = int(confidence_bp)
        self.mask_col = ""
        self.prev_col = ""
        self.state.register(self)

    @abstractmethod
    def select(self, work: pd.DataFrame) -> pd.Series:
        """The rule's own day mask over the prepared frame (a plain bool
        column; a missing reading is never a selection)."""

    @property
    def signal_reference(self) -> float:
        """The recorded signal's bar (the fires sit BEYOND it)."""
        return self.state.gap_bar

    def compute(self, frame: pd.DataFrame) -> tuple[
            pd.DataFrame, dict[tuple[str, int], SideEvidence]]:
        """The rule over the fetched frame — (events, evidence) from the
        shared state (``no_jump`` builds its richer digest itself)."""
        self.state.prepare(frame)
        return (self.state.events(self),
                self.state.evidence().get(self.sub_type_code, {}))


class OneSidedNoActionRule(NoActionRule):
    """A ONE-SIDED no-action rule (sub types 6605..6609): it blocks the
    ONE action its measured days say loses — the rule row ships that side
    only — and leaves the other side of the same day free. Its rule row's
    informational validity reading is the no-action tier's own: the
    DECLINED action measured negative on the security's marked days over
    at least ``config.NO_ACTION_MIN_FIRES`` measured days."""

    value_unit: str = "sigma"     # the recorded signal's unit

    def __init__(self, sec_type_code: int, state: JumpDayState | None = None,
                 confidence_bp: int = cfg.NO_JUMP_CONF_BP) -> None:
        super().__init__(sec_type_code, state, confidence_bp)
        self.study = NoActionStudy.model_validate(cfg.NO_ACTION_STUDY)

    @property
    def declined_action(self) -> int:
        return int(self.sides[0])

    @property
    def declined_word(self) -> str:
        return ("buy" if self.declined_action == cfg.ACTION_BUY else "sell")

    def factors(self) -> dict[str, float | int | None]:
        """The line's own bars, documented on the rule row."""
        return {}

    def row_params(self, ev: SideEvidence,
                   action_code: int) -> tuple[NoActionParams, bool]:
        """The rule row's payload + validity reading — the DECLINED
        action's measured cost on this security's marked days."""
        ev = ev if isinstance(ev, SideEvidence) else SideEvidence()
        n = int(ev.n or 0)
        d = ev.dir_ave_pct
        passed = d is not None and d < 0.0 and n >= cfg.NO_ACTION_MIN_FIRES
        gate = NoActionGate(
            declined=self.declined_word, bar_pct=0.0,
            min_fires=cfg.NO_ACTION_MIN_FIRES, n=n, dir_ave_pct=d,
            hit_rate=ev.hit_rate, passed=passed)
        return self.build_params(gate, ev, action_code), bool(passed)

    def build_params(self, gate: GateDigest, ev: SideEvidence,
                     action_code: int) -> NoActionParams:
        """The row's constant definition + the measured record + the
        declined action's evidence + the validity reading."""
        return NoActionParams(
            kind=self.mask_name,
            declined=self.declined_word,
            gap_bar=self.state.gap_bar,
            gap_std_window=self.state.gap_std_window,
            gap_std_min_periods=self.state.gap_std_min_periods,
            confidence_bp=self.confidence_bp,
            value_unit=self.value_unit,
            factors=self.factors(),
            condition=self.condition_text(),
            study=self.study,
            gate=gate,                     # type: ignore[arg-type]
            performance=ev)


class NoClimaxBuyRule(OneSidedNoActionRule):
    """no_climax_buy (sub_type 6607, index only) — NO BUY on an index UP
    jump on a VOLUME CLIMAX: the day's amount at least
    ``NA_CLIMAX_TURNOVER_X`` times the code's own normal (its prior
    252-row mean). The blow-off: buying measured −52bp date-equal on all
    six lenses (both halves −114 / −34), selling pays. No turnover
    reading (a young or missing amount history) = no fire."""

    sub_type_code = cfg.SUB_TYPE_NO_CLIMAX_BUY
    rule_entry = cfg.RULE_ENTRY_NO_CLIMAX_BUY
    mask_name = "no_climax_buy"
    sides = (cfg.ACTION_BUY,)

    def select(self, work: pd.DataFrame) -> pd.Series:
        return (work["jump"] & (work["dz"] > 0.0)
                & (work["turnover_x"] >= cfg.NA_CLIMAX_TURNOVER_X))

    def factors(self) -> dict[str, float | int | None]:
        return {"turnover_x": cfg.NA_CLIMAX_TURNOVER_X,
                "turnover_window": cfg.NA_TURNOVER_WINDOW,
                "turnover_min_periods": cfg.NA_TURNOVER_MIN_PERIODS}

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        return (
            "NO BUY on an index up jump (> "
            f"{self.state.gap_bar}σ) on a volume climax (amount ≥ "
            f"{cfg.NA_CLIMAX_TURNOVER_X:g}× its own "
            f"{cfg.NA_TURNOVER_WINDOW}r normal) — the blow-off; the "
            "day's sell side is free."
        )

class NoBreakoutSellRule(OneSidedNoActionRule):
    """no_breakout_sell (sub_type 6606, all three scopes) — NO SELL on
    the UP jump that CONTINUES: an index up jump under the volume-climax
    bar; any stock up jump; an ETF up jump the market JOINED that does
    not land on an already-observed large rise. Buying measured positive
    on every lens there (index +29bp date-equal at a 67% row hit, stock
    +112bp, etf +130bp) — selling loses."""

    sub_type_code = cfg.SUB_TYPE_NO_BREAKOUT_SELL
    rule_entry = cfg.RULE_ENTRY_NO_BREAKOUT_SELL
    mask_name = "no_breakout_sell"
    sides = (cfg.ACTION_SELL,)

    def select(self, work: pd.DataFrame) -> pd.Series:
        up = work["jump"] & (work["dz"] > 0.0)
        if self.sec_type == "index":
            return up & (work["turnover_x"] < cfg.NA_CLIMAX_TURNOVER_X)
        if self.sec_type == "etf":
            return (up & (work["jump_breadth"] >= cfg.NA_LONE_SHARE_MAX)
                    & (work["prior_mv"] < cfg.NA_PRIOR_RISE_PCT))
        return up

    def factors(self) -> dict[str, float | int | None]:
        if self.sec_type == "index":
            return {"turnover_x_under": cfg.NA_CLIMAX_TURNOVER_X,
                    "turnover_window": cfg.NA_TURNOVER_WINDOW}
        if self.sec_type == "etf":
            return {"joined_share_min": cfg.NA_LONE_SHARE_MAX,
                    "prior_move_under_pct": cfg.NA_PRIOR_RISE_PCT,
                    "prior_days": cfg.NA_PRIOR_DAYS}
        return {}

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        head = (
            "an index up jump under the volume-climax turnover "
            f"(< {cfg.NA_CLIMAX_TURNOVER_X:g}× normal)"
            if self.sec_type == "index" else
            "an ETF up jump the market joined (≥"
            f"{cfg.NA_LONE_SHARE_MAX:.0%} breadth, ≥ "
            f"{cfg.NA_LONE_MIN_UNIVERSE} ETFs) off an un-observed rise "
            f"(prior-5r EMA6 move < {cfg.NA_PRIOR_RISE_PCT:g}%)"
            if self.sec_type == "etf" else
            "any stock up jump"
        )
        return f"NO SELL on {head} — the move continues; the buy side is free."

class NoCapitulationSellRule(OneSidedNoActionRule):
    """no_capitulation_sell (sub_type 6605, all three scopes) — NO SELL
    on the DOWN jump that REVERTS: an index down jump on light turnover
    (under ``NA_LIGHT_TURNOVER_X`` its normal — an un-participated drop)
    or on an already-observed large fall; a stock down jump on an
    already-observed large fall (the EMA6 fell ``NA_PRIOR_FALL_PCT`` or
    more over the prior 5 rows); an ETF down jump the market joined, or a
    lone one without a large rise before it. The signal tier's standing
    rule (sharp falls revert) split by what the earlier days already
    showed: buying measured +41 / +50 / +85bp date-equal on all six
    lenses — selling loses."""

    sub_type_code = cfg.SUB_TYPE_NO_CAPITULATION_SELL
    rule_entry = cfg.RULE_ENTRY_NO_CAPITULATION_SELL
    mask_name = "no_capitulation_sell"
    sides = (cfg.ACTION_SELL,)

    def select(self, work: pd.DataFrame) -> pd.Series:
        dn = work["jump"] & (work["dz"] < 0.0)
        fall = work["prior_mv"] <= cfg.NA_PRIOR_FALL_PCT
        if self.sec_type == "index":
            return dn & ((work["turnover_x"] < cfg.NA_LIGHT_TURNOVER_X)
                         | fall)
        if self.sec_type == "etf":
            lone = work["jump_breadth"] < cfg.NA_LONE_SHARE_MAX
            joined = work["jump_breadth"] >= cfg.NA_LONE_SHARE_MAX
            return dn & ((lone & (work["prior_mv"] < cfg.NA_PRIOR_RISE_PCT))
                         | joined)
        return dn & fall

    def factors(self) -> dict[str, float | int | None]:
        common = {"prior_fall_pct": cfg.NA_PRIOR_FALL_PCT,
                  "prior_days": cfg.NA_PRIOR_DAYS}
        if self.sec_type == "index":
            return {**common, "turnover_x_under": cfg.NA_LIGHT_TURNOVER_X,
                    "turnover_window": cfg.NA_TURNOVER_WINDOW}
        if self.sec_type == "etf":
            return {"lone_share_max": cfg.NA_LONE_SHARE_MAX,
                    "prior_rise_under_pct": cfg.NA_PRIOR_RISE_PCT,
                    "prior_days": cfg.NA_PRIOR_DAYS}
        return common

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        head = (
            "an index down jump that reverts (turnover < "
            f"{cfg.NA_LIGHT_TURNOVER_X:g}× normal, or a prior-5r EMA6 "
            f"fall ≥ {cfg.NA_PRIOR_FALL_PCT:g}%)"
            if self.sec_type == "index" else
            "an ETF down jump that reverts (breadth ≥ "
            f"{cfg.NA_LONE_SHARE_MAX:.0%}, or a lone one off an "
            "un-observed rise)"
            if self.sec_type == "etf" else
            "a stock down jump after an observed large fall "
            f"(EMA6 ≤ −{cfg.NA_PRIOR_FALL_PCT:g}% over 5r)"
        )
        return f"NO SELL on {head} — buying measured a gain; the buy side is free."

class NoLoneJumpBuyRule(OneSidedNoActionRule):
    """no_lone_jump_buy (sub_type 6608, etf only) — NO BUY on the ETF
    jump the market did NOT join: under ``NA_LONE_SHARE_MAX`` of the
    universe's ETFs jump the same way that date — an UP jump, or a DOWN
    jump landing on an already-observed large rise. A lone ETF jump
    (small and mid-sized funds' idiosyncratic spike, not a thin print —
    the fade grows with turnover) measured −227bp date-equal on all six
    lenses over 1,248 dates; no breadth reading = no fire."""

    sub_type_code = cfg.SUB_TYPE_NO_LONE_JUMP_BUY
    rule_entry = cfg.RULE_ENTRY_NO_LONE_JUMP_BUY
    mask_name = "no_lone_jump_buy"
    sides = (cfg.ACTION_BUY,)

    def select(self, work: pd.DataFrame) -> pd.Series:
        return (work["jump"] & (work["jump_breadth"] < cfg.NA_LONE_SHARE_MAX)
                & ((work["dz"] > 0.0)
                   | (work["prior_mv"] >= cfg.NA_PRIOR_RISE_PCT)))

    def factors(self) -> dict[str, float | int | None]:
        return {"lone_share_max": cfg.NA_LONE_SHARE_MAX,
                "min_universe": cfg.NA_LONE_MIN_UNIVERSE,
                "prior_rise_pct": cfg.NA_PRIOR_RISE_PCT,
                "prior_days": cfg.NA_PRIOR_DAYS}

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        return (
            "NO BUY on an ETF jump the market did not join (< "
            f"{cfg.NA_LONE_SHARE_MAX:.0%} same-way breadth over ≥ "
            f"{cfg.NA_LONE_MIN_UNIVERSE} ETFs; an up jump, or a down "
            f"jump on an observed large rise ≥ "
            f"{cfg.NA_PRIOR_RISE_PCT:g}%) — a lone jump fades; the "
            "sell side is free."
        )

class NoPanicSellRule(OneSidedNoActionRule):
    """no_panic_sell (sub_type 6609, etf only) — the usual no-action rule
    BEYOND the jump day: NO SELL on an ETF NON-jump day whose close sits
    ``NA_PANIC_BELOW_EMA_PCT`` or further below its EMA6 — the
    panic-sell state; ETFs revert to their short average (buying measured
    +77bp date-equal on all six lenses, both halves +92 / +64, in every
    size tercile of the universe). Every day in the state fires; the row
    keeps its OWN spacing (the code's previous day in the state). Not
    shipped on index (the >= 2023 half collapses to the drift) or stock
    (the state is the stock drift — no increment)."""

    sub_type_code = cfg.SUB_TYPE_NO_PANIC_SELL
    rule_entry = cfg.RULE_ENTRY_NO_PANIC_SELL
    mask_name = "no_panic_sell"
    sides = (cfg.ACTION_SELL,)
    on_jump_day = False
    own_prev = True
    value_col = "_na_panic_dist"
    value_unit = "pct"

    @property
    def signal_reference(self) -> float:
        return -cfg.NA_PANIC_BELOW_EMA_PCT

    def select(self, work: pd.DataFrame) -> pd.Series:
        # a NON-jump day is a day WITH a close reading (the warm-up head
        # has no bar yet and is no reading)
        return (np.isfinite(work["_close_sig"]) & ~work["jump"]
                & (work["px_vs_ema"] <= cfg.NA_PANIC_BELOW_EMA_PCT))

    def factors(self) -> dict[str, float | int | None]:
        return {"below_ema_pct": cfg.NA_PANIC_BELOW_EMA_PCT}

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        return (
            "NO SELL on an ETF non-jump day whose close sits ≤ "
            f"{-cfg.NA_PANIC_BELOW_EMA_PCT:g}% vs its EMA6 (the panic "
            "state — every day in it fires, cutoff = the previous state "
            "day) — ETFs revert to their short average; the buy side is "
            "free."
        )


class ConflictState:
    """The CONFLICT state of ONE scope frame (2026-12-16, user-directed
    "study more to populate more no action; ok to add compounding to
    study signal combination") — shared by the two conflict no-action
    rules: which (code, date) rows carry a POSITIVE custom fire (the
    run's OWN three positive rules — their event frames, computed first
    in the same run, are injected via ``set_inputs``) and which carry a
    REGULAR-family signal of each side (analysis_signals.history_signals,
    confidence >= 0, fetched per scope by the runner — the custom tier's
    daily step runs AFTER analysis_signals in the chain, so the fires are
    same-day current). A conflict rule marks the intersection: a positive
    custom fire whose day an OPPOSITE-side regular signal also fired.

    Compute layout (cudf-dtypes; the module docstring's host boundary):
    ``prepare_gap_frame`` on the fetched frame (the trend / blend /
    blend_ok the events + evidence read), then the flags as composite
    int64 keys (code id x span + day) matched by ONE ``np.searchsorted``
    per side and attached to the frame as host bool arrays (the proxy's
    own ``__setitem__`` conversion — verified cudf.pandas 26.08); the
    fired rows + the per-code evidence materialize in ONE host pass over
    the code blocks (``JumpDayState``'s shape, jump-free)."""

    def __init__(self, sec_type_code: int,
                 confidence_bp: int = cfg.NO_JUMP_CONF_BP) -> None:
        self.sec_type_code = int(sec_type_code)
        self.sec_type = _SEC_TYPE_WORD[self.sec_type_code]
        self.confidence_bp = int(confidence_bp)
        self.rules: list["NoConflictRule"] = []
        self.positive_events: pd.DataFrame | None = None
        self.regular_fires: pd.DataFrame | None = None
        self._frame_id: int | None = None
        self._work: pd.DataFrame | None = None
        self._host: dict[str, np.ndarray] = {}
        self._events: dict[str, pd.DataFrame] = {}
        self._evidence: dict[int, dict[tuple[str, int], SideEvidence]] = {}

    # -- registration + the inputs ------------------------------------------

    def register(self, rule: "NoConflictRule") -> None:
        """A conflict rule joins the state: its mask / previous-position
        columns are named here (registration order = emission order)."""
        rule.mask_col = f"_na_{rule.mask_name}"
        rule.prev_col = f"_na_prev_{rule.mask_name}"
        self.rules.append(rule)

    def set_inputs(self, positive_events: pd.DataFrame | None,
                   regular_fires: pd.DataFrame | None) -> None:
        """The run's inputs — the POSITIVE rules' concatenated event
        frames (the same run's computed fires; a frame of the
        SIGNALS_OUT_COLUMNS shape) and the scope's REGULAR-family fire
        rows (code, date, action). Either may be empty (an honest
        absence: no positive fires or no regular evidence — no marks)."""
        self.positive_events = positive_events
        self.regular_fires = regular_fires

    def prepare(self, frame: pd.DataFrame) -> pd.DataFrame:
        """The scope frame with every conflict column — built once per
        frame object (the scope's conflict rules read the SAME prepared
        frame)."""
        if self._work is None or self._frame_id != id(frame):
            self._build(frame)
            self._frame_id = id(frame)
        return self._work

    def events(self, rule: "NoConflictRule") -> pd.DataFrame:
        """The rule's fired rows (the host pass's materialized events)."""
        return self._events[rule.mask_col]

    def evidence(self) -> dict[int, dict[tuple[str, int], SideEvidence]]:
        """The per-(code, declined action) digest of every conflict
        rule."""
        return self._evidence

    # -- the build -----------------------------------------------------------

    def _build(self, frame: pd.DataFrame) -> None:
        work = prepare_gap_frame(frame)
        self._attach_fire_flags(work)
        for rule in self.rules:
            work[rule.mask_col] = rule.select(work)
            _attach_prev_position(work, rule.mask_col,
                                  f"{rule.mask_col}_pos", rule.prev_col)
        self._work = work
        self._host_pass()

    def _attach_fire_flags(self, work: pd.DataFrame) -> None:
        """The four flag columns (whole-frame, ONE host boundary): which
        rows carry a positive custom fire of each side (the run's own
        events) and a regular-family fire of each side (the fetched
        rows). The flags match on (code, day) composite keys — code ids
        from ONE ``np.unique`` over the frame's codes, days as
        ``datetime64[D]`` ordinals; a missing reading (either input
        empty) reads all-False."""
        codes = host_array(work["code"])
        days = (host_array(work["date"]).astype("datetime64[D]")
                .astype(np.int64))
        uniq = np.unique(codes)
        day_min = int(days.min()) if len(days) else 0
        span = int(days.max() - day_min) + 1 if len(days) else 1
        cid = np.searchsorted(uniq, codes)
        row_keys = cid * span + (days - day_min)
        # the fire frames may carry codes the FRAME does not (the run's
        # scope includes codes whose fetch returned no rows — a code
        # whose every bar is OHLC-estimated): a searchsorted position for
        # such a code is an arbitrary OTHER code's id, and its keys would
        # collide with that code's range — filter the inputs to the
        # frame's codes first
        uniq_set = set(str(c) for c in uniq.tolist())

        def side_keys(df: pd.DataFrame | None, action_code: int) -> np.ndarray:
            if df is None or df.empty:
                return np.empty(0, dtype=np.int64)
            known = np.asarray(
                [c in uniq_set for c in df["code"]], dtype=bool)
            if not known.all():
                df = df[known]
                if df.empty:
                    return np.empty(0, dtype=np.int64)
            c = np.searchsorted(uniq, np.asarray(df["code"], dtype=object))
            d = (np.asarray(df["date"]).astype("datetime64[D]")
                 .astype(np.int64) - day_min)
            a = np.asarray(df["action"]).astype(np.int64)
            return np.sort((c * span + d)[a == action_code])

        def flag(keys: np.ndarray) -> np.ndarray:
            if not len(keys):
                return np.zeros(len(row_keys), dtype=bool)
            pos = np.searchsorted(keys, row_keys)
            pos_c = np.clip(pos, 0, len(keys) - 1)
            return keys[pos_c] == row_keys

        pe, rf = self.positive_events, self.regular_fires
        work["_na_pos_fire_buy"] = flag(side_keys(pe, cfg.ACTION_BUY))
        work["_na_pos_fire_sell"] = flag(side_keys(pe, cfg.ACTION_SELL))
        work["_na_reg_fire_buy"] = flag(side_keys(rf, cfg.ACTION_BUY))
        work["_na_reg_fire_sell"] = flag(side_keys(rf, cfg.ACTION_SELL))

    # -- the ONE host pass ---------------------------------------------------

    def _host_pass(self) -> None:
        """Unwrap the prepared columns ONCE, then per rule its fired rows
        (a flat positional gather — the approved host pattern) and, over
        the code blocks, the per-(code, declined action) digest (the
        structural loop is over the code groups)."""
        work = self._work
        names = ["code", "date", "trend", "gap_sig", "blend", "blend_ok"]
        for rule in self.rules:
            names += [rule.mask_col, rule.prev_col]
        self._host = {name: host_array(work[name])
                      for name in dict.fromkeys(names)}
        self._events = {rule.mask_col: self._emit(rule)
                        for rule in self.rules}
        self._evidence = self._evidence_pass()

    def _emit(self, rule: "NoConflictRule") -> pd.DataFrame:
        """The rule's fired rows — one per marked day (its ONE declined
        side) at the fixed negative confidence, with the spacing since
        the row's previous marked day (its own spacing): the traded rows
        since it, their marked-day density (2 / rows since; 1.0 at a
        code's first) and the recorded signal (the day's gap reading in
        σ units vs reference 0.0 — the fires sit beyond it, the excess
        POSITIVE on every fire)."""
        h = self._host
        codes_arr = h["code"]
        dates_arr = h["date"]
        fires = np.flatnonzero(h[rule.mask_col])
        prev = h[rule.prev_col][fires]
        has_prev = prev >= 0.0
        spans = np.where(has_prev, fires - prev + 1.0, 1.0).astype(
            np.int64)
        cutoffs = np.where(
            has_prev, dates_arr[np.maximum(prev, 0.0).astype(np.int64)],
            dates_arr[fires])
        shares = np.where(has_prev, 2.0 / spans, 1.0)
        ev_conf = np.full(len(fires), rule.confidence_bp, dtype=np.int64)
        values = h["gap_sig"][fires]
        real_pd = getattr(pd, "_fsproxy_slow", pd)
        streams = [
            materialize_gap_events(
                [str(c) for c in codes_arr[fires]], dates_arr[fires],
                [int(action_code)] * len(fires),
                [int(t) for t in h["trend"][fires]],
                [float(v) for v in values],
                cutoffs, [int(s) for s in spans], [float(s) for s in shares],
                self.sec_type_code, int(rule.sub_type_code),
                float(rule.signal_reference), ev_conf)
            for action_code in rule.sides]
        return (real_pd.concat(streams, ignore_index=True)
                if len(streams) > 1 else streams[0])

    def _evidence_pass(
        self,
    ) -> dict[int, dict[tuple[str, int], SideEvidence]]:
        """The conflict rules' informational digest per (code, declined
        action): the DECLINED action's sign-aligned forward blend over
        the code's marked days whose full 20d future is realized —
        positive = acting paid there (the no-action tier's own reading)."""
        h = self._host
        codes_arr = h["code"]
        dates_arr = h["date"]
        n = len(codes_arr)
        measured = h["blend_ok"] & np.isfinite(h["blend"])
        change = np.r_[True, codes_arr[1:] != codes_arr[:-1]]
        starts = np.flatnonzero(change)
        ends = np.r_[starts[1:], n]
        out: dict[int, dict[tuple[str, int], SideEvidence]] = {
            int(rule.sub_type_code): {} for rule in self.rules}
        for i, start in enumerate(starts):
            end = int(ends[i])
            code = str(codes_arr[start])
            m_all = measured[start:end]
            b = h["blend"][start:end]
            for rule in self.rules:
                sel = h[rule.mask_col][start:end] & m_all
                k = int(sel.sum())
                if k == 0:
                    continue
                sign = (1.0 if rule.declined_action == cfg.ACTION_BUY
                        else -1.0)
                aligned = sign * b[sel]
                action = int(rule.declined_action)
                out[int(rule.sub_type_code)][(code, action)] = SideEvidence(
                    n=k,
                    dir_ave_pct=round(float(aligned.mean()) * 100, 4),
                    hit_rate=round(float((aligned > 0).mean()), 4),
                    through=np.datetime_as_string(
                        dates_arr[start:end][sel].max(), unit="D"))
        return out


class NoConflictRule(CustomRule):
    """The base of the tier's CONFLICT no-action rules (sub types
    6610/6611, 2026-12-16): the COMPOUNDING CANCEL lens as a mark — a
    day a POSITIVE custom rule fired whose OPPOSITE-side REGULAR-family
    signal (analysis_signals.history_signals, confidence >= 0) fired the
    SAME day. The declined action is the one the custom rule fired; the
    mark is the fixed NEGATIVE confidence (advice AGAINST the action,
    never the inverse action). The measured record rides the row
    (``cfg.NO_ACTION_CONFLICT_STUDY``): the marked cohorts fail their own
    side's gate everywhere and the kept populations measure positive —
    the marks are the conflicted tail, not the rule. The rule row's
    informational validity reading is the no-action tier's own: the
    DECLINED action measured negative on the security's marked days over
    at least ``config.NO_ACTION_MIN_FIRES`` measured days."""

    mask_name: str = ""            # the sub type label — names the columns
    value_unit: str = "sigma"      # the recorded signal = the day's gap
                                   # reading (the larger gauge) in σ

    def __init__(self, sec_type_code: int, state: ConflictState,
                 confidence_bp: int = cfg.NO_JUMP_CONF_BP) -> None:
        self.sec_type_code = int(sec_type_code)
        self.sec_type = _SEC_TYPE_WORD[self.sec_type_code]
        self.state = state
        self.confidence_bp = int(confidence_bp)
        self.mask_col = ""
        self.prev_col = ""
        self.study = NoActionStudy.model_validate(
            cfg.NO_ACTION_CONFLICT_STUDY)
        self.state.register(self)

    @property
    def declined_action(self) -> int:
        return int(self.sides[0])

    @property
    def declined_word(self) -> str:
        return ("buy" if self.declined_action == cfg.ACTION_BUY else "sell")

    @property
    def signal_reference(self) -> float:
        """The recorded signal's bar — the fires sit BEYOND 0 (every
        fire's gap reading is positive)."""
        return 0.0

    @abstractmethod
    def select(self, work: pd.DataFrame) -> pd.DataFrame:
        """The rule's own day mask over the prepared frame (the flag
        columns' AND)."""

    def factors(self) -> dict[str, float | int | None]:
        return {"window_rows": 0}

    def compute(self, frame: pd.DataFrame) -> tuple[
            pd.DataFrame, dict[tuple[str, int], SideEvidence]]:
        """The rule over the fetched frame — (events, evidence) from the
        shared state."""
        self.state.prepare(frame)
        return (self.state.events(self),
                self.state.evidence().get(self.sub_type_code, {}))

    def row_params(self, ev: SideEvidence,
                   action_code: int) -> tuple[NoActionParams, bool]:
        """The rule row's payload + validity reading — the DECLINED
        action's measured cost on this security's marked days."""
        ev = ev if isinstance(ev, SideEvidence) else SideEvidence()
        n = int(ev.n or 0)
        d = ev.dir_ave_pct
        passed = d is not None and d < 0.0 and n >= cfg.NO_ACTION_MIN_FIRES
        gate = NoActionGate(
            declined=self.declined_word, bar_pct=0.0,
            min_fires=cfg.NO_ACTION_MIN_FIRES, n=n, dir_ave_pct=d,
            hit_rate=ev.hit_rate, passed=passed)
        return self.build_params(gate, ev, action_code), bool(passed)

    def build_params(self, gate: GateDigest, ev: SideEvidence,
                     action_code: int) -> NoActionParams:
        """The row's constant definition + the measured record + the
        declined action's evidence + the validity reading (the gauge
        constants document the RECORDED signal's construction — the
        day's gap reading in the tier's 2Y σ)."""
        return NoActionParams(
            kind=self.mask_name,
            declined=self.declined_word,
            gap_bar=self.signal_reference,
            gap_std_window=cfg.GAP_STD_WINDOW,
            gap_std_min_periods=cfg.GAP_STD_MIN_PERIODS,
            confidence_bp=self.confidence_bp,
            value_unit=self.value_unit,
            factors=self.factors(),
            condition=self.condition_text(),
            study=self.study,
            gate=gate,                     # type: ignore[arg-type]
            performance=ev)


class NoConflictBuyRule(NoConflictRule):
    """no_conflict_buy (sub_type 6610, all three scopes) — NO BUY on a
    custom positive BUY fire whose day a REGULAR-family SELL signal
    fired: the compounding cancel (the cofire study — a trigger with an
    opposite-side signal present measured worse in 26 of 28 family-
    sides). The marked cohort: a top-tail day wearing the custom
    reversal's costume — the rebound it would buy is already over
    (index −39bp date-equal on 5 of 6 lenses, etf −40 / 6 of 6, stock
    −60 / 6 of 6; the kept buys measure positive everywhere)."""

    sub_type_code = cfg.SUB_TYPE_NO_CONFLICT_BUY
    rule_entry = cfg.RULE_ENTRY_NO_CONFLICT_BUY
    mask_name = "no_conflict_buy"
    sides = (cfg.ACTION_BUY,)

    def select(self, work: pd.DataFrame) -> pd.DataFrame:
        return (work["_na_pos_fire_buy"] & work["_na_reg_fire_sell"])

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        return (
            "NO BUY on a custom rule's BUY fire the day a regular-family "
            "SELL signal fired on the same security (the compounding "
            "cancel — the day is a top-tail day; the rebound is already "
            "gone); the sell side is free."
        )


class NoConflictSellRule(NoConflictRule):
    """no_conflict_sell (sub_type 6611, all three scopes) — NO SELL on a
    custom positive SELL fire whose day a REGULAR-family BUY signal
    fired: the cancel's sell mirror (the day is a washout day — the
    exit-timing sell's top is already behind it and selling into the
    wash is the worst fill). The marked cohort: index −39bp date-equal
    on 6 of 6 lenses, etf −85 (t −12.8), stock −128 (t −12.1); the kept
    sells measure positive everywhere."""

    sub_type_code = cfg.SUB_TYPE_NO_CONFLICT_SELL
    rule_entry = cfg.RULE_ENTRY_NO_CONFLICT_SELL
    mask_name = "no_conflict_sell"
    sides = (cfg.ACTION_SELL,)

    def select(self, work: pd.DataFrame) -> pd.DataFrame:
        return (work["_na_pos_fire_sell"] & work["_na_reg_fire_buy"])

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        return (
            "NO SELL on a custom rule's SELL fire the day a "
            "regular-family BUY signal fired on the same security (the "
            "compounding cancel — the day is a washout day; the exit's "
            "top is already gone); the buy side is free."
        )


def no_action_rules(
    sec_type_code: int,
    breadth_frame: pd.DataFrame | None = None,
    conflict_state: ConflictState | None = None,
) -> tuple[CustomRule, ...]:
    """The scope's NO-ACTION rules over ONE shared ``JumpDayState`` — the
    one-sided rules in the study's precedence order, then ``no_jump``
    (it registers last and takes the direction-neutral remainder), then
    the non-jump-day rule where it ships:
      index  no_climax_buy, no_breakout_sell, no_capitulation_sell, no_jump
      etf    no_lone_jump_buy, no_capitulation_sell, no_breakout_sell,
             no_jump, no_panic_sell   (``breadth_frame`` = the universe
             frame of a NARROWED run — see ``JumpDayState``)
      stock  no_breakout_sell, no_capitulation_sell, no_jump
    SINCE 2026-12-16 the two CONFLICT rules (sub types 6610/6611, the
    compounding cancel) join the scope on the separate ``conflict_state``
    the runner feeds with the positive fires + the regular fires — both
    shipped in every scope (the 2026-12-16 study passed on all three)."""
    state = JumpDayState(sec_type_code, breadth_frame=breadth_frame)
    sec_type = _SEC_TYPE_WORD[int(sec_type_code)]
    rules: list[CustomRule] = []
    if sec_type == "index":
        rules += [NoClimaxBuyRule(sec_type_code, state),
                  NoBreakoutSellRule(sec_type_code, state),
                  NoCapitulationSellRule(sec_type_code, state)]
    elif sec_type == "etf":
        rules += [NoLoneJumpBuyRule(sec_type_code, state),
                  NoCapitulationSellRule(sec_type_code, state),
                  NoBreakoutSellRule(sec_type_code, state)]
    else:
        rules += [NoBreakoutSellRule(sec_type_code, state),
                  NoCapitulationSellRule(sec_type_code, state)]
    rules.append(NoJumpRule(sec_type_code, state=state))
    if sec_type == "etf":
        rules.append(NoPanicSellRule(sec_type_code, state))
    if conflict_state is not None:
        rules.append(NoConflictBuyRule(sec_type_code, conflict_state))
        rules.append(NoConflictSellRule(sec_type_code, conflict_state))
    return tuple(rules)


# ---------------------------------------------------------------------------
# rule 4 — no_jump (sub_type 6604, 2026-12-13): the NO-ACTION rule
# ---------------------------------------------------------------------------

class NoJumpRule(NoActionRule):
    """The no_jump rule (signal_sub_type 6604, 2026-12-13) — the tier's
    first NO-ACTION rule: the day whose CLOSE-TO-CLOSE gap reads beyond
    the bar in σ units (the CLOSE gauge alone) fires BOTH sides at a
    fixed NEGATIVE confidence — NO BUY and NO SELL, neither buy nor sell
    on a jump day (advice against the action, never the inverse action).
    Direction-neutral (an up jump and a down jump alike). SINCE THE
    PRIOR-KNOWLEDGE STUDY (2026-12-13, user-directed "study and add
    history 5d or more day ema ... and ohlc and close to close gap as
    prior knowledge to make no action decision ... increase more
    actions") it is the DIRECTION-NEUTRAL REMAINDER: the one-sided rules
    of the scope (``no_action_rules``) take the jump days whose side the
    earlier days resolve and no_jump fires on the rest — a day no
    reading resolves keeps both marks. THE BAR was set by the 2-year
    audit before any code was written (config.NO_JUMP_AUDIT — the module
    docstring carries the study): the SMALLEST bar whose jump days stay
    within the no-action rarity budget in every scope AND whose next jump
    day comes within ``near_days`` traded rows at least twice as often as
    on the other days. THE EX-RIGHTS GUARD (``_close_gauge``): a
    close-to-close move the board's daily limit cannot produce is no
    reading — the stock series the tier reads is unadjusted, so a
    bonus-share ex-date would otherwise read as a jump. THE RULE ROW's
    validity reading is the rule's own premise on the security (the
    near-extreme lift over ALL its jump days, at least ``min_fires`` of
    them); its evidence is the measured cost of acting on the security's
    NEUTRAL jump days (the declined action, sign aligned) split by the
    jump's direction, plus the near-extreme ladder. The shared
    ``JumpDayState`` owns the frame; the host boundary is the fired rows'
    positional gather + the per-code near-extreme counts (the module
    docstring). The recorded signal is the day's close-to-close gap in σ
    units vs reference = the bar — the excess is POSITIVE on every
    fire."""

    sub_type_code = cfg.SUB_TYPE_NO_JUMP
    rule_entry = cfg.RULE_ENTRY_NO_JUMP
    mask_name = "no_jump"
    one_sided = False

    def __init__(
        self,
        sec_type_code: int,
        state: JumpDayState | None = None,
        gap_bar: float = cfg.NO_JUMP_BAR,
        gap_std_window: int = cfg.GAP_STD_WINDOW,
        gap_std_min_periods: int = cfg.GAP_STD_MIN_PERIODS,
        near_days: int = cfg.NO_JUMP_NEAR_DAYS,
        near_horizons: tuple[int, ...] = cfg.NO_JUMP_NEAR_HORIZONS,
        lift_min: float = cfg.NO_JUMP_LIFT_MIN,
        min_fires: int = cfg.NO_JUMP_MIN_FIRES,
        confidence_bp: int = cfg.NO_JUMP_CONF_BP,
        audit: dict = cfg.NO_JUMP_AUDIT,
    ) -> None:
        """The rule over a SHARED state (the scope's no-action rules —
        its bars are the state's), or over its own when built standalone
        (then the ``gap_*`` arguments build it)."""
        if state is None:
            state = JumpDayState(sec_type_code, gap_bar, gap_std_window,
                                 gap_std_min_periods)
        super().__init__(sec_type_code, state, confidence_bp)
        self.near_days = int(near_days)
        self.near_horizons = tuple(int(h) for h in near_horizons)
        self.lift_min = float(lift_min)
        self.min_fires = int(min_fires)
        self.audit = NoJumpAudit.model_validate(audit)

    @property
    def gap_bar(self) -> float:
        return self.state.gap_bar

    @property
    def gap_std_window(self) -> int:
        return self.state.gap_std_window

    @property
    def gap_std_min_periods(self) -> int:
        return self.state.gap_std_min_periods

    def select(self, work: pd.DataFrame) -> pd.Series:
        """Every jump day — registered LAST, so the state hands it the
        jump days no one-sided rule took."""
        return work["jump"]

    # -- the compute ---------------------------------------------------------

    def compute(self, frame: pd.DataFrame) -> tuple[pd.DataFrame,
                                                    dict[tuple[str, int],
                                                         NoJumpEvidence]]:
        """The rule over the fetched [code, date, open, close] frame —
        (events, evidence): ``events`` — both sides of every NEUTRAL jump
        day (the jump days no one-sided rule resolved — NO BUY + NO SELL
        at the fixed negative confidence, with the fire-day trend / the
        previous jump day / their spacing / its jump-day share) in the
        SIGNALS_OUT_COLUMNS shape; ``evidence`` — the per-(code,
        action_code) digest for the rules rows (the cost of acting on
        the code's neutral jump days + its near-extreme ladder; a code
        with no neutral jump day carries none)."""
        if frame.empty:
            return frame, {}

        # the shared state owns the frame + the ONE host pass (the fired
        # rows' positional gather + the per-code digests — the module
        # docstring); this rule's richer digest reads its host arrays
        self.state.prepare(frame)
        events = self.state.events(self)
        if events.empty:
            return events, {}
        return events, self._evidence()

    def _evidence(self) -> dict[tuple[str, int], NoJumpEvidence]:
        """The per-(code, action_code) digest of the NEUTRAL jump days
        (the host boundary's second half): the cost of acting on them
        split by the jump's direction + the near-extreme ladder over ALL
        the code's jump days (the premise) + their typical spacing. A
        code with no neutral jump day carries none."""
        st = self.state
        codes_arr = st.host("code")
        dates_arr = st.host("date")
        close_sig = st.host("_close_sig")
        jump = st.host("jump")
        blend = st.host("blend")
        blend_ok = st.host("blend_ok")
        dz = st.host("dz")
        neutral = st.host(self.mask_col)

        n = len(codes_arr)
        change = np.r_[True, codes_arr[1:] != codes_arr[:-1]]
        starts = np.flatnonzero(change)
        ends = np.r_[starts[1:], n]
        cid = np.cumsum(change) - 1
        fires = np.flatnonzero(jump)

        # rows to the NEXT jump day of the same code (-1 = the code ends
        # first)
        tau = np.full(n, -1, dtype=np.int64)
        if len(fires):
            idx = np.searchsorted(fires, np.arange(n), side="right")
            has = idx < len(fires)
            jj = np.minimum(idx, len(fires) - 1)
            tau = np.where(has & (cid[fires[jj]] == cid),
                           fires[jj] - np.arange(n), -1)
        measured = blend_ok & np.isfinite(blend)
        evidence: dict[tuple[str, int], NoJumpEvidence] = {}
        for i, start in enumerate(starts):
            end = int(ends[i])
            nm = neutral[start:end]
            if not nm.any():
                continue    # no neutral jump day: the rule fired nothing
            code = str(codes_arr[start])
            mm = np.isfinite(close_sig[start:end])
            m = measured[start:end]
            b = blend[start:end]
            up_sel = nm & (dz[start:end] > 0.0) & m
            dn_sel = nm & (dz[start:end] < 0.0) & m
            nm_m = nm & m
            seen = tau[start:end][nm & (tau[start:end] > 0)]
            near = self._near_legs(jump[start:end], mm,
                                   tau[start:end], end - start)
            through = (np.datetime_as_string(dates_arr[start:end][nm_m].max(),
                                             unit="D")
                       if nm_m.any() else None)
            for action_code, sign in ((cfg.ACTION_BUY, 1.0),
                                      (cfg.ACTION_SELL, -1.0)):
                all_dir = self._digest(nm_m, b, sign)
                evidence[(code, action_code)] = NoJumpEvidence(
                    n=all_dir.n, dir_ave_pct=all_dir.dir_ave_pct,
                    hit_rate=all_dir.hit_rate, through=through,
                    up=self._digest(up_sel, b, sign),
                    down=self._digest(dn_sel, b, sign),
                    near=near,
                    median_days_to_next=(float(np.median(seen))
                                         if len(seen) else None))
        return evidence

    # -- the per-code digest pieces (host numpy, inside the boundary) ------

    def _near_legs(self, jm: np.ndarray, mm: np.ndarray, tau: np.ndarray,
                   n_i: int) -> tuple[NoJumpNearLeg, ...]:
        """The code's near-extreme ladder: per horizon, on the jump days
        whose next ``h`` rows are realized (and on the other measurable
        days) how often the next jump day came within them. Either side
        can be unmeasured — a code whose only jump days sit inside its
        LAST ``h`` rows has no realized jump-day window (rate None) while
        its earlier days still see those jumps (base > 0): the lift is
        None then, never a quotient (the 2026-12-13 etf-scope corner)."""
        after = n_i - 1 - np.arange(n_i)
        legs: list[NoJumpNearLeg] = []
        for h in self.near_horizons:
            live = after >= h
            near = (tau >= 1) & (tau <= h)
            rsel = jm & live
            bsel = mm & ~jm & live
            r_n, b_n = int(rsel.sum()), int(bsel.sum())
            rate = float(near[rsel].mean()) if r_n else None
            base = float(near[bsel].mean()) if b_n else None
            lift = (rate / base
                    if rate is not None and base else None)
            legs.append(NoJumpNearLeg(
                days=h, n=r_n, rate=rate, base=base, lift=lift))
        return tuple(legs)

    @staticmethod
    def _digest(sel: np.ndarray, blend: np.ndarray,
                sign: float) -> NoJumpDirection:
        """The sign-aligned forward blend over the selected MEASURED rows
        (``sel`` already requires a finite blend): what acting (the sign
        = the declined action's side) measured on them."""
        n = int(sel.sum())
        if n == 0:
            return NoJumpDirection()
        aligned = sign * blend[sel]
        return NoJumpDirection(
            n=n, dir_ave_pct=round(float(aligned.mean()) * 100, 4),
            hit_rate=round(float((aligned > 0).mean()), 4))

    # -- the rule row's payload ---------------------------------------------

    def empty_evidence(self) -> NoJumpEvidence:
        """A security with no jump day: the empty no_jump digest."""
        return NoJumpEvidence()

    def gate_for(self, ev: NoJumpEvidence) -> NoJumpGate:
        """The rule's informational validity reading — its own premise on
        the security: the near-extreme lift at the proof horizon over at
        least ``min_fires`` measured jump days (never a suppressor)."""
        leg = next((x for x in ev.near if x.days == self.near_days), None)
        lift = leg.lift if leg is not None else None
        n = leg.n if leg is not None else 0
        return NoJumpGate(
            near_days=self.near_days, lift_min=self.lift_min,
            min_fires=self.min_fires, n=n, lift=lift,
            passed=(lift is not None and n >= self.min_fires
                    and lift >= self.lift_min))

    def row_params(self, ev: SideEvidence,
                   action_code: int) -> tuple[NoJumpParams, bool]:
        """The no_jump rule row's payload + validity reading — the
        premise reading (``gate_for``), the same on both sides."""
        ev = ev if isinstance(ev, NoJumpEvidence) else NoJumpEvidence()
        gate = self.gate_for(ev)
        return self.build_params(gate, ev, action_code), gate.passed

    def _remainder_word(self) -> str:
        """What stays direction-neutral on this security type (the
        one-sided rules' complement — ``no_action_rules``)."""
        return {
            "index": "an index down jump on normal or heavy turnover "
                     "with no observed large fall",
            "etf": "an ETF up jump the market joined that lands on an "
                   "observed large rise, and any ETF jump with no "
                   "breadth reading",
            "stock": "a stock down jump with no observed large fall",
        }.get(self.sec_type, "the unresolved jump days")

    def condition_text(self) -> str:
        """The plain-language trigger sentence (the rule_params
        condition)."""
        audit = self.audit
        return (
            "NO BUY + NO SELL on the close-to-close jump day (|cc gap| "
            f"> {self.gap_bar}σ of its own trailing "
            f"{self.gap_std_window}-row σ; an ex-rights break is no "
            "reading) — direction-neutral, the jump days no one-sided "
            f"rule resolves ({self._remainder_word()}); the bar was set "
            f"by the 2-year audit {audit.window_start}.."
            f"{audit.window_end}."
        )

    def build_params(self, gate: NoJumpGate, ev: NoJumpEvidence,
                     action_code: int) -> NoJumpParams:
        """The row's constant definition + the audit record + the side's
        evidence + the premise reading."""
        return NoJumpParams(
            gap_bar=self.gap_bar,
            gap_std_window=self.gap_std_window,
            gap_std_min_periods=self.gap_std_min_periods,
            confidence_bp=self.confidence_bp,
            near_days=self.near_days,
            audit=self.audit,
            condition=self.condition_text(),
            gate=gate,
            performance=ev,
        )

    # -- the gauge (the shared helper; kept on the rule for the study
    # replays that call it on a prepared frame) -----------------------------

    def move_cap(self, code: pd.Series):
        """The ex-rights guard's cap per row (``_move_cap`` — the widest
        daily move of the instrument's board + a rounding margin)."""
        return _move_cap(self.sec_type, code)

    def close_gauge(self, work: pd.DataFrame) -> pd.DataFrame:
        """The rule's CLOSE gauge on a prepared frame (``_close_gauge``:
        the EX-RIGHTS GUARD, then the σ reading — whole-frame grouped
        ops; the studies' caches replay it, so every reading measures
        the shipped gauge)."""
        return _close_gauge(work, self.sec_type, self.gap_std_window,
                            self.gap_std_min_periods)
