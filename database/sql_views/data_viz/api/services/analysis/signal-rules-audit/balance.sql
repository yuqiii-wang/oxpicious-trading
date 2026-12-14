-- serves: GET /api/analysis/signals-audit/balance
-- The side-balance LADDER of the Signal Rules Audit page: every row of
-- analysis_signals.signal_side_balance at the scope — one row per
-- (series anchor, side, bar step) with the step's band measures, the
-- cumulative at-bar view, the walk-forward edge and the EVEN row (the
-- thin side's interpolated bar matching the other side's shipped
-- fires, carrying the stylized long/flat stance comparison). The page
-- groups the rows into series client-side (series_sub_type) and reads
-- the series label off the anchor's decoded sub type.
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
--   signal_type_decode: fragment — labelDecodeSql("signal_type", "b.signal_type")
--   series_sub_type_decode: fragment — labelDecodeSql("signal_sub_type", "b.series_sub_type")
--   action_decode: fragment — labelDecodeSql("action", "b.action")
SELECT b.signal_type,
       {{signal_type_decode}}        AS signal_type_label,
       b.series_sub_type,
       {{series_sub_type_decode}}    AS series_sub_type_label,
       b.action,
       {{action_decode}}             AS action_label,
       b.bar_step,
       b.is_shipped,
       b.is_even,
       b.bar_def,
       b.params,
       b.n_cells,
       b.n_cells_pass,
       b.n_episodes,
       b.n_fires,
       b.edge_bp,
       b.hit_rate,
       b.t_stat,
       b.n_ungated,
       b.edge_ungated_bp,
       b.hit_ungated,
       b.n_wf,
       b.edge_wf_bp,
       b.hit_wf,
       b.n_fires_at_bar,
       b.edge_at_bar_bp,
       b.edge_ungated_at_bar_bp,
       b.edge_wf_at_bar_bp,
       b.excess_wf_at_bar_bp,
       b.stance,
       to_char(b.as_of, 'YYYY-MM-DD') AS as_of,
       -- the stamp reads in the repo's display zone (the monitor / ai views' convention)
       to_char(b.computed_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS') AS computed_at
FROM analysis_signals.signal_side_balance b
WHERE b.sec_type = {{sec_type}}::smallint
ORDER BY b.signal_type, b.series_sub_type, b.action, b.bar_step
