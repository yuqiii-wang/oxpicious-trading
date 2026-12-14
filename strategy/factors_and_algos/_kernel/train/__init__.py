"""The kernel trainer package (the UI "Train Model" entry point).

Submodules:
  - ``loss``            the Calmar-under-DD-cap grade (the one loss)
  - ``evaluate``        the in-memory evaluation seam (fetch-once,
                        segment swaps, per-code backtests, risk score)
  - ``search``          the coordinate sweep + the temporal arrangements
                        (the training-method + arrangement studies)
  - ``persist``         the trained ``algo_configs`` row upsert
  - ``training_store``  the ``training_runs`` / ``training_trials`` ledger
  - ``__main__``        the CLI (``python -m
                        strategy.factors_and_algos._kernel.train``)
"""
