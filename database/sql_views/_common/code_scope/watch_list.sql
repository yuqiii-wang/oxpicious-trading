-- The WATCH-LIST code scope (_common.code_scope.CodeScope.resolve,
-- --codes 'watch'): the user-curated rows of strategy.watch_list for the
-- sec_type, resolved at RUN TIME — the daily forecast's scope (the
-- singleton tail hook + the tier safety-net steps + the Forecast page's
-- Selected-mode run). Pure user curation: no importance-rank or close-row
-- admission is applied (a watched code without bars is skipped per code
-- by the pipeline's own no-data path), never a stored list.
-- Executed by _common/code_scope.py (CodeScope.resolve).
-- args:
--   sec_type: value text — 'index' / 'etf' / 'stock' / 'debt'
    SELECT wl.code
    FROM strategy.watch_list wl
    WHERE wl.sec_type = {{sec_type}}::text
    ORDER BY wl.code
