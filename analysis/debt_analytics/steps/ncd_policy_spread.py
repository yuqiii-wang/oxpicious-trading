"""NCD-vs-policy-rate step — the 1Y NCD yield curves by rating against
the two PBoC policy rates they are read against (the MLF operation rate
and the 7D OMO reverse-repo rate), with the six spreads ->
analysis.debt_ncd_policy_spread.

Each policy rate is a STEP over its operation days: the latest
observation on or before the date, carried at most
``tender_carry_days`` calendar days (the monthly cadence + grace) —
past that the rate is unknown (NULL). The MLF observations are the
source table's tenders plus the config's verified schedule of the six
single-rate tenders the OMO bulletins stopped carrying; 2025-02-25 is
the last one (MLF is a multiple-price tender since 2025-03-25), so the
MLF leg ends there by design.

Layout per cudf-dtypes: the step functions are gather/index algorithms
over the small observation arrays — the ONE sanctioned host core
(unwrapped once via host_array, searchsorted on raw host arrays); the
spreads are elementwise arithmetic on frame columns."""
from __future__ import annotations

import numpy as np
import pandas as pd

from _common.df_utils import host_array

from analysis.debt_analytics import config
from analysis.debt_analytics.data_definitions import NCD_POLICY_SPREAD_OUT_COLUMNS

_DAY = "datetime64[D]"


class NcdPolicySpreadStep:
    """Builds the analysis.debt_ncd_policy_spread frame from the NCD 1Y
    frame, the debt calendar and the two policy-rate observation
    frames."""

    def __init__(self, cfg: config.DebtAnalyticsConfig, ncd: pd.DataFrame,
                 calendar: pd.DataFrame, mlf_tenders: pd.DataFrame,
                 omo_7d: pd.DataFrame) -> None:
        self.cfg = cfg
        self.ncd = ncd
        self.calendar = calendar
        self.mlf_tenders = mlf_tenders
        self.omo_7d = omo_7d

    def build(self) -> pd.DataFrame:
        if self.ncd.empty or self.calendar.empty:
            return pd.DataFrame(columns=NCD_POLICY_SPREAD_OUT_COLUMNS)
        calendar = self.calendar.sort_values("date").reset_index(drop=True)
        calendar_days = self._days(calendar["date"])

        mlf_days, mlf_rates = self._observations(
            self.mlf_tenders, "mlf_rate",
            extra=self.cfg.mlf_tender_schedule)
        omo_days, omo_rates = self._observations(self.omo_7d, "omo_rate_7d")
        rates = calendar.copy()
        rates["mlf_rate"] = self._step_rate(calendar_days, mlf_days, mlf_rates)
        rates["omo_rate_7d"] = self._step_rate(calendar_days, omo_days, omo_rates)

        out = self.ncd.merge(rates, on="date", how="left")
        for name, _ in self.cfg.ncd_curves:
            yield_col = f"{name}_1y"
            out[f"ncd_spread_mlf_{name[4:]}"] = out[yield_col] - out["mlf_rate"]
            out[f"ncd_spread_omo_{name[4:]}"] = out[yield_col] - out["omo_rate_7d"]
        return (out.sort_values("date").reset_index(drop=True)
                [NCD_POLICY_SPREAD_OUT_COLUMNS])

    # -- host core ---------------------------------------------------------

    @staticmethod
    def _days(dates: pd.Series) -> np.ndarray:
        """A datetime64[us] frame column as a raw host datetime64[D]
        array (the step functions work in whole calendar days)."""
        return host_array(dates.to_numpy()).astype(_DAY)

    def _observations(self, frame: pd.DataFrame, rate_col: str, *,
                      extra: tuple[tuple[str, float], ...] = ()) -> tuple[np.ndarray, np.ndarray]:
        """The policy rate's observation days and rates (sorted, NaN
        rates dropped), plus any scheduled observation on a day the
        source table does not cover (a source tender wins a tie)."""
        if frame.empty:
            days = np.empty(0, dtype=_DAY)
            rates = np.empty(0, dtype=np.float64)
        else:
            days = self._days(frame["date"])
            rates = host_array(frame[rate_col].to_numpy(dtype=np.float64, na_value=np.nan))
            keep = ~np.isnan(rates)
            days, rates = days[keep], rates[keep]
        if extra:
            extra_days = np.array([day for day, _ in extra], dtype=_DAY)
            extra_rates = np.array([rate for _, rate in extra], dtype=np.float64)
            unsourced = ~np.isin(extra_days, days)
            days = np.concatenate([days, extra_days[unsourced]])
            rates = np.concatenate([rates, extra_rates[unsourced]])
        order = np.argsort(days, kind="stable")
        return days[order], rates[order]

    def _step_rate(self, calendar_days: np.ndarray, obs_days: np.ndarray,
                   obs_rates: np.ndarray) -> np.ndarray:
        """The latest observation on or before each calendar day, NULL
        where there is none or it is older than the carry horizon."""
        if obs_days.size == 0:
            return np.full(calendar_days.size, np.nan)
        last = np.searchsorted(obs_days, calendar_days, side="right") - 1
        has = last >= 0
        picked = np.where(has, last, 0)
        age_days = (calendar_days - obs_days[picked]).astype("int64")
        return np.where(
            has & (age_days <= self.cfg.tender_carry_days),
            obs_rates[picked], np.nan)
