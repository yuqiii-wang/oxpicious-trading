"""Treasury-curve PCA step — the level / slope / curvature principal
components of the ChinaBond treasury curve's daily changes ->
analysis.debt_curve_pca (cumulative scores + the evidenced variance
shares).

POINT-IN-TIME (no look-ahead): each date's loadings are the
eigenvectors of the covariance of the daily yield changes over a
TRAILING window ending on that date — ``pca_window`` changes, the 5y
lookback cap (2026-12-15; was EXPANDING from the curve's first date);
the first ``pca_min_changes`` change days reuse the fit estimated at
that day. Labels: level = the
first component (all loadings one sign, made positive); slope = the
other component most correlated with a short-negative / long-positive
ramp (sign: the longest tenor's loading minus the shortest's > 0);
curvature = the remaining one (sign: the ``curvature_belly`` loading >
0). Each day's change is projected on that day's loadings, the
projection is restated as the factor's CONTRIBUTION to a named market
metric (level -> the average yield; slope -> the longest-minus-shortest
spread; curvature -> belly minus half the two wings) and cumulated from
the curve's first date (base 0), so every score reads in yield units.

KEPT COLUMNS (the 2026-12-06 study's evidence bar,
temp_scripts/treasury_curve_pca_signal_study*_2026-12-06.*): the three
cumulative scores, the SLOPE factor's variance share (the beyond-calm
regime conditioning — the one per-factor share with measured ordering)
and the TOP-3 share (the decomposition-quality metric, ~90%+). The
near-constant level / curvature shares and the per-tenor loadings table
(formerly analysis.debt_curve_pca_loadings) carried none and are no
longer persisted — the loadings stay internal: the projections need
them, nothing else does.

Layout per cudf-dtypes: the eigendecomposition has no cuDF-native form —
the whole fit is ONE sanctioned host-numpy core. The nine-tenor matrix
is unwrapped once via host_array at entry; the scores go back onto the
curve's own date frame."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import host_array
from _common.lookback import MAX_LOOKBACK

from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import CURVE_PCA_OUT_COLUMNS

# Column index of each labelled factor inside the loading matrix.
_LEVEL, _SLOPE, _CURVATURE = 0, 1, 2


class CurvePcaStep:
    """Builds the analysis.debt_curve_pca scores frame from the treasury
    curve frame (the config's tenor columns)."""

    def __init__(self, cfg: config.DebtAnalyticsConfig,
                 curve: pd.DataFrame) -> None:
        columns = cfg.curve_columns
        if len(columns) < 3:
            raise ValueError(
                "curve PCA needs at least three tenors "
                f"(config.curve_tenors has {len(columns)})")
        if cfg.curvature_belly not in columns[1:-1]:
            raise ValueError(
                f"curvature_belly {cfg.curvature_belly!r} must be an "
                "interior tenor of config.curve_tenors")
        self.cfg = cfg
        self.curve = curve

    def build(self) -> pd.DataFrame:
        """Returns the scores frame over the curve's full history; a
        date with any tenor missing has no curve and drops out."""
        columns = list(self.cfg.curve_columns)
        curve = self.curve.dropna(subset=columns)
        if len(curve) < 2:
            return pd.DataFrame(columns=CURVE_PCA_OUT_COLUMNS)
        curve = curve.sort_values("date").reset_index(drop=True)

        n_tenor = len(columns)
        yields = np.column_stack([
            host_array(curve[col].to_numpy(dtype=np.float64, na_value=np.nan))
            for col in columns])                              # (T, n), in %
        changes = np.diff(yields, axis=0)                     # row s = change INTO date s+1

        eigenvalues, eigenvectors = self._trailing_eigen(
            changes, self.cfg.pca_window, self.cfg.pca_min_changes)
        loadings, shares = self._label_factors(eigenvalues, eigenvectors)
        projections = np.einsum("tik,ti->tk", loadings, changes)
        named = projections * self._named_metric_scale(loadings)

        # The first date is the base (0); it and the first change dates
        # share the initial-window fit for the shares.
        n_date = len(curve)
        scores = np.zeros((n_date, 3))
        scores[1:] = np.cumsum(named, axis=0)
        share_rows = np.vstack([shares[0], shares]) * 100.0

        scores_frame = curve[["date"]].copy()
        scores_frame["level"] = scores[:, _LEVEL]
        scores_frame["slope"] = scores[:, _SLOPE]
        scores_frame["curvature"] = scores[:, _CURVATURE]
        scores_frame["var_share_slope"] = share_rows[:, _SLOPE]
        scores_frame["var_share_top3"] = share_rows.sum(axis=1)
        return scores_frame[CURVE_PCA_OUT_COLUMNS]

    # -- host core ---------------------------------------------------------

    @staticmethod
    def _trailing_eigen(changes: np.ndarray, window: int,
                        min_changes: int) -> tuple[np.ndarray, np.ndarray]:
        """Eigendecomposition of the TRAILING-window covariance of the
        changes at every row: row t uses the last ``window`` changes
        ending at it (the head truncates — count = t + 1); the rows
        before ``min_changes`` reuse the covariance at row
        ``min_changes - 1``. Returns eigenvalues (T, n) descending and
        the matching eigenvectors (T, n, n) with vectors[t][:, k] the
        k-th one."""
        t_len, n = changes.shape
        # sliding sums over the trailing window (cumsum differences —
        # cs[t] - cs[t - window], cs[-1] = 0)
        cs = np.cumsum(np.vstack([np.zeros((1, n)), changes]), axis=0)
        cs2 = np.cumsum(np.vstack([np.zeros((1, n, n)),
                                   changes[:, :, None] * changes[:, None, :]]),
                        axis=0)
        lo = np.maximum(np.arange(1, t_len + 1) - window, 0)
        count = (np.arange(1, t_len + 1, dtype=np.float64) - lo)[:, None]
        first = cs[1:] - cs[lo]
        second = cs2[1:] - cs2[lo]
        mean = first / count
        covariance = second / count[:, :, None] - mean[:, :, None] * mean[:, None, :]
        last_shared = min(min_changes, t_len) - 1
        covariance[: last_shared + 1] = covariance[last_shared]
        eigenvalues, eigenvectors = np.linalg.eigh(covariance)
        order = np.argsort(eigenvalues, axis=1)[:, ::-1]
        eigenvalues = np.take_along_axis(eigenvalues, order, axis=1)
        eigenvectors = np.take_along_axis(eigenvectors, order[:, None, :], axis=2)
        return eigenvalues, eigenvectors

    def _label_factors(self, eigenvalues: np.ndarray,
                       eigenvectors: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Sign- and shape-fixed loadings (T, n, 3) + variance shares
        (T, 3) from the eigenpairs (see the module docstring)."""
        n = eigenvectors.shape[1]
        level = eigenvectors[:, :, 0]
        level = np.where((level.sum(axis=1) < 0)[:, None], -level, level)

        # slope = whichever of the 2nd / 3rd component is the more
        # ramp-like (unit vectors: the plain dot product ranks |corr|).
        ramp = np.linspace(-1.0, 1.0, n)
        second, third = eigenvectors[:, :, 1], eigenvectors[:, :, 2]
        third_is_slope = np.abs(third @ ramp) > np.abs(second @ ramp)
        slope = np.where(third_is_slope[:, None], third, second)
        curvature = np.where(third_is_slope[:, None], second, third)
        slope_share = np.where(third_is_slope, eigenvalues[:, 2], eigenvalues[:, 1])
        curvature_share = np.where(third_is_slope, eigenvalues[:, 1], eigenvalues[:, 2])
        slope = np.where(((slope[:, -1] - slope[:, 0]) < 0)[:, None], -slope, slope)
        belly = self.cfg.curve_columns.index(self.cfg.curvature_belly)
        curvature = np.where((curvature[:, belly] < 0)[:, None], -curvature, curvature)

        loadings = np.stack([level, slope, curvature], axis=2)
        total = eigenvalues.sum(axis=1)
        shares = np.column_stack(
            [eigenvalues[:, 0], slope_share, curvature_share]) / total[:, None]
        return loadings, shares

    def _named_metric_scale(self, loadings: np.ndarray) -> np.ndarray:
        """Per date, the unit-norm projection -> its contribution to the
        named metric: (T, 3) scale factors (the named metric read off
        the unit loading vector)."""
        belly = self.cfg.curve_columns.index(self.cfg.curvature_belly)
        return np.column_stack([
            loadings[:, :, _LEVEL].mean(axis=1),
            loadings[:, -1, _SLOPE] - loadings[:, 0, _SLOPE],
            loadings[:, belly, _CURVATURE]
            - 0.5 * (loadings[:, 0, _CURVATURE] + loadings[:, -1, _CURVATURE]),
        ])
