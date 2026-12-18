"""builds.bond.credit_curve — ChinaBond CREDIT-bond yield-curve builder.

Aggregates temps/chinabond/chinabond_bzqx_<credit_curve>_YYYY.csv yearly
files (12 curves × years, downloads.bond.chinabond) into the LONG-format
credit-curve frame → stats.debt_credit_curve
(date, credit_curve, tenor) × {yield_pct, spread_pct}, where spread_pct is
the same-tenor ChinaBond TREASURY yield (the source of
stats.debt_treasury) on the same date. CSV ONLY — canonical CSVs are
produced by downloads (xlsx->csv conversion); a missing CSV next to its
xlsx source is a downloads bug and raises.

cudf layout (per cudf-dtypes): file parsing is whole-frame pandas
(read → regex-clean → safe_to_datetime → Series.map(BOND_TENOR_CODE) →
pivot_table aggfunc="last"), all cuDF-native. The ONE sanctioned host
boundary is the pivot→long reshape and the treasury-wide→long melt: the
2D value grids unwrap ONCE via ``to_numpy(dtype=float64, na_value=nan)``
inside ``_pivot_to_long`` and rematerialize through the REAL DataFrame
ctor (``pd.DataFrame._fsproxy_slow``) — mid-flow hybrids stay banned.
``Series.map(dict)`` on the tenor-token string column is cuDF-native
(no numba engine has touched the module when the builder runs inside
builds.bond — the pipeline imports initialize no CUDA kernels before
this point).
"""
from __future__ import annotations

import glob
import os
import re

import numpy as np
import pandas as pd

from downloads._common import read_build_csv
from builds._commons.safe_parse import safe_to_datetime
from _common.df_utils import column_subset, host_array, py_date_scalar, safe_columns
from _common.labels import (
    BOND_TENOR_CODE,
    BOND_TENOR_SHORT_MAX_CODE,
    BOND_TENOR_STD_MAX_CODE,
    CREDIT_CURVE_CODE,
)
from builds._commons.row_emission import records_from_frame
from builds.bond.chinabond_day import is_day_csv_name, read_day_csv_long
from builds.bond.paths import CHINABOND_DIR

import logging
logger = logging.getLogger(__name__)

TABLE = "stats.debt_credit_curve"
KEY_COLUMNS = ["date", "credit_curve", "tenor"]

TREASURY_PREFIX = "chinabond_bzqx_treasury_bond"

# Exact source-file parse: chinabond_bzqx_<credit_curve>_<YYYY>.csv — the
# curve labels carry underscores (mtn_aa_plus, lgbv_aa_2), so a glob/prefix
# test CANNOT identify the curve (chinabond_bzqx_mtn_aa_*.csv also matches
# mtn_aa_plus files — the 2026-11-28 first run read 21 files twice, once
# under the WRONG curve code). The parse is exact: strip the fixed prefix,
# the label is everything before the final _YYYY.
RE_CREDIT_CSV = re.compile(r"^chinabond_bzqx_([a-z0-9_]+)_(\d{4})\.csv$")
# The DAY-file twin (user-directed 2026-12-17 deep-history crawl — the year
# export serves only the current year, so 2018–2019 arrives per-date):
# chinabond_bzqx_<credit_curve>_<YYYYMMDD>.csv — same label parse, the
# suffix is the session date.
RE_CREDIT_DAY_CSV = re.compile(r"^chinabond_bzqx_([a-z0-9_]+)_(\d{8})\.csv$")

# Legacy 标准期限说明 token shapes found in the older year files (2020-2022
# era; full inventory over all 91 source CSVs 2026-11-28) → the canonical
# site token. Applied BEFORE the BOND_TENOR_CODE lookup; anything still
# unmapped drops with a warning (the vocabulary IS the verified site union).
TENOR_ALIASES: dict[str, str] = {
    "0y": "0d",
    "0.5y": "6m",
    "0.333333y": "4m",
    "0.416667y": "5m",
    "0.583333y": "7m",
    "0.666667y": "8m",
    "0.833333y": "10m",
    "0.916667y": "11m",
}


def parse_credit_csv_name(basename: str) -> tuple[str, int] | None:
    """`chinabond_bzqx_<label>_<YYYY>.csv` → (label, year), else None.

    The DAY-file twin (`..._<YYYYMMDD>.csv`, the deep-history crawl's
    per-date files) parses the same way — the label is what every caller
    keys on; the year comes from the date's year."""
    m = RE_CREDIT_CSV.match(basename)
    if m:
        return (m.group(1), int(m.group(2)))
    m = RE_CREDIT_DAY_CSV.match(basename)
    if m:
        try:
            return (m.group(1), int(m.group(2)[:4]))
        except ValueError:
            return None
    return None

# The real DataFrame ctor — under cudf.pandas the proxy ctor cannot take
# raw host ndarrays; `_fsproxy_slow` is the unwrapped class (missing when
# cudf.pandas is inactive, hence the getattr default). Same for concat:
# the melted chunks are REAL host frames, and the proxy concat would
# attempt (and log a fallback for) every host-frame concat.
_real_DataFrame = getattr(pd.DataFrame, "_fsproxy_slow", pd.DataFrame)
_real_concat = getattr(pd.concat, "_fsproxy_slow", pd.concat)


def assert_credit_curve_converted(source_dir: str = CHINABOND_DIR) -> None:
    """Every credit-curve xlsx must have its canonical csv counterpart.

    A 0-byte xlsx is the downloads confirmed-empty MARKER (a day/year the
    source answered with an error page) — no rows to convert, no CSV owed.
    """
    xl: set[str] = set()
    cs: set[str] = set()
    for p in glob.glob(os.path.join(source_dir, "chinabond_bzqx_*.xlsx")):
        if os.path.getsize(p) == 0:
            continue
        parsed = parse_credit_csv_name(os.path.basename(p).replace(".xlsx", ".csv"))
        if parsed and parsed[0] in CREDIT_CURVE_CODE:
            xl.add(os.path.basename(p).replace(".xlsx", ".csv"))
    for p in glob.glob(os.path.join(source_dir, "chinabond_bzqx_*.csv")):
        parsed = parse_credit_csv_name(os.path.basename(p))
        if parsed and parsed[0] in CREDIT_CURVE_CODE:
            cs.add(os.path.basename(p))
    missing = sorted(xl - cs)
    if missing:
        raise FileNotFoundError(
            f"[CREDIT-CURVE] {len(missing)} chinabond credit-curve xlsx have no "
            f"converted CSV (e.g. {missing[:3]}) — downloads conversion bug, "
            f"fix downloads instead of reading xlsx in builds"
        )


class CreditCurveBuilder:
    """Source files → the LONG credit-curve frame (and its DB write path).

    Holds the two label vocabularies (curve → SMALLINT code, tenor token →
    SMALLINT code) and the source-dir globbing; ``build`` returns a frame
    with the DB column names (date, credit_curve, tenor, yield_pct,
    spread_pct) ready for :meth:`to_rows` / :meth:`insert_missing`.
    """

    def __init__(self, source_dir: str = CHINABOND_DIR) -> None:
        self.source_dir = source_dir

    # ------------------------------------------------------------------
    # Source discovery
    # ------------------------------------------------------------------
    def credit_files_by_curve(self) -> dict[str, list[str]]:
        """Per-curve sorted CSV paths, keyed by the EXACT filename parse —
        a label-prefixed glob would catch longer sibling labels
        (chinabond_bzqx_mtn_aa_* also matches mtn_aa_plus files)."""
        out: dict[str, list[str]] = {label: [] for label in CREDIT_CURVE_CODE}
        for path in self.credit_files_all():
            label, _year = parse_credit_csv_name(os.path.basename(path))
            if label in out:
                out[label].append(path)
        return out

    def credit_files_all(self) -> list[str]:
        """Flat sorted list of every credit-curve CSV (pipeline discovery)."""
        files: list[str] = []
        for path in sorted(glob.glob(os.path.join(self.source_dir, "chinabond_bzqx_*.csv"))):
            parsed = parse_credit_csv_name(os.path.basename(path))
            if parsed and parsed[0] in CREDIT_CURVE_CODE:
                files.append(path)
        return sorted(files)

    def treasury_files(self) -> list[str]:
        """The treasury yearly CSVs (the spread basis — glob ALL years:
        the spread needs the same-date treasury yield whatever year the
        credit files cover, and 7 small files are cheaper than the
        year-overlap dance)."""
        return sorted(glob.glob(os.path.join(self.source_dir, f"{TREASURY_PREFIX}_*.csv")))

    # ------------------------------------------------------------------
    # Reading (one file → long chunk)
    # ------------------------------------------------------------------
    @staticmethod
    def _read_curve_csv(path: str, curve_code: int | None = None) -> pd.DataFrame | None:
        """One converted chinabond CSV (long 日期/标准期限说明/标准期限(年)/收益率(%))
        → a LONG chunk [date, credit_curve?, tenor, yield_pct].

        ``curve_code=None`` reads the TREASURY file (no credit_curve column).
        Tenor tokens map through BOND_TENOR_CODE (Series.map — cuDF-native);
        unmapped tokens (a token outside the registered vocabulary) drop the
        row — the vocabulary IS the verified site union, so an unknown token
        means the site changed and the row must not silently mis-tenor.

        The DAY-file schema (user-directed 2026-12-17 deep-history crawl)
        normalizes to the same three columns before this tail runs —
        date from the filename, tokens from the numeric 标准期限(年)
        (builds.bond.chinabond_day).
        """
        if is_day_csv_name(os.path.basename(path)):
            df = read_day_csv_long(path)
        else:
            try:
                df = read_build_csv(path, dtype={"日期": str, "标准期限说明": str})
            except Exception:
                return None
        if df is None or len(df) == 0:
            return None
        needed = ["日期", "标准期限说明", "收益率(%)"]
        if column_subset(df, needed) != needed:
            return None
        # ISO date strings only (the downloads conversion writes 2024/01/02
        # slash dates — normalize then regex-gate, as chinabond.py does)
        df["日期"] = df["日期"].astype(str).str.strip().str.replace("/", "-", regex=False)
        df = df[df["日期"].str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)]
        if len(df) == 0:
            return None
        # ISO-guaranteed by the regex above — clean format fast path
        # (pd.to_datetime(errors="coerce") is not implemented in cuDF)
        df["date"] = safe_to_datetime(df["日期"]).astype("datetime64[ns]")
        df = df.dropna(subset=["date"])
        # tenor TOKEN = the 标准期限说明 value verbatim (0d, 7d, 1.5m, 30y …)
        # — the BOND_TENOR_CODE keys ARE these tokens, after absorbing the
        # legacy token shapes through TENOR_ALIASES (verified against the
        # downloaded files 2026-11-28: only d/m/y unit suffixes occur)
        token = df["标准期限说明"].astype(str).str.strip().str.lower()
        token = token.map(TENOR_ALIASES).fillna(token)
        df["tenor"] = token.map(BOND_TENOR_CODE)
        n_unknown = int(df["tenor"].isna().sum())
        if n_unknown:
            logger.warning(
                "    [CREDIT-CURVE] %s: %d rows with unregistered tenor tokens dropped",
                os.path.basename(path), n_unknown,
            )
        df = df.dropna(subset=["tenor"])
        if len(df) == 0:
            return None
        df["yield_pct"] = pd.to_numeric(df["收益率(%)"], errors="coerce")
        df = df.dropna(subset=["yield_pct"])
        if len(df) == 0:
            return None
        df["credit_curve"] = np.int64(-1) if curve_code is None else np.int64(curve_code)
        return df[["date", "credit_curve", "tenor", "yield_pct"]]

    @staticmethod
    def _pivot_to_long(chunk: pd.DataFrame, curve_code: int | None = None) -> pd.DataFrame:
        """(date, tenor) → yield pivot (dedupe last, as chinabond.py) then
        back to a LONG frame — the sanctioned host boundary.

        The melt runs over HOST ndarrays (one unwrap of the 2D yield grid
        via the null-safe to_numpy, dates/tcodes tiled to match C order)
        and rematerializes through the REAL DataFrame ctor. ``curve_code``
        (a scalar, attached as one int64 fill after the ctor) survives the
        reshape — the pivot indexes it away.
        """
        if chunk is None or len(chunk) == 0:
            return pd.DataFrame()
        wide = chunk.pivot_table(
            index="date", columns="tenor", values="yield_pct", aggfunc="last",
        )
        host = wide.to_pandas() if hasattr(wide, "to_pandas") else wide
        tcols = safe_columns(host)
        dates = host_array(np.asarray(host.index))
        vals = host[tcols].to_numpy(dtype="float64", na_value=np.nan)
        n_d, n_c = vals.shape
        long = _real_DataFrame({
            "date": np.broadcast_to(dates[:, None], (n_d, n_c)).ravel(),
            "tenor": np.tile(np.asarray(tcols, dtype="int64"), n_d),
            "yield_pct": vals.ravel(),
        })
        if curve_code is not None:
            long["credit_curve"] = np.int64(curve_code)
        return long.dropna(subset=["yield_pct"]).reset_index(drop=True)

    @staticmethod
    def _append_mean_tenors(credit: pd.DataFrame) -> pd.DataFrame:
        """Append the three composite mean tenors per (date, credit_curve)
        inside the host REAL DataFrame boundary (zero cuDF fallbacks):
          all   (32) — mean across all published standard tenors (0..31)
          short (33) — mean across short standard tenors (<= 1y, 0..17)
          long  (34) — mean across long standard tenors (> 1y, 18..31;
                       curves with no > 1y tenors such as NCD emit none)

        spread_pct averages the bucket's non-null same-tenor credit spreads
        (apples-to-apples, never maturity-mismatched against CGB all)."""
        std = credit[credit["tenor"] <= BOND_TENOR_STD_MAX_CODE]
        if len(std) == 0:
            return credit
        buckets = (
            (BOND_TENOR_CODE["all"], std),
            (BOND_TENOR_CODE["short"], std[std["tenor"] <= BOND_TENOR_SHORT_MAX_CODE]),
            (BOND_TENOR_CODE["long"], std[std["tenor"] > BOND_TENOR_SHORT_MAX_CODE]),
        )
        parts: list[pd.DataFrame] = [credit]
        for tenor_code, sub in buckets:
            if len(sub) == 0:
                continue
            agg = sub.groupby(["date", "credit_curve"], as_index=False, sort=False).agg(
                yield_pct=("yield_pct", "mean"),
                spread_pct=("spread_pct", "mean"),
            )
            agg["yield_pct"] = agg["yield_pct"].round(4)
            agg["spread_pct"] = agg["spread_pct"].round(4)
            agg["tenor"] = np.int64(tenor_code)
            parts.append(agg[["date", "tenor", "yield_pct", "credit_curve", "spread_pct"]])
        return _real_concat(parts, ignore_index=True)

    # ------------------------------------------------------------------
    # Build
    # ------------------------------------------------------------------
    def build(
        self,
        files: list[str] | None = None,
        treasury_files: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        verbose: bool = True,
    ) -> pd.DataFrame:
        """Credit-curve CSVs → the LONG frame with credit spreads.

        Args:
            files: credit-curve CSVs to read (incremental mode — the caller
                   pre-filters to files overlapping the missing keys' years).
                   None globs all. The TREASURY side always globs all years:
                   the spread join needs the same-date treasury yield.
        Returns columns [date, credit_curve, tenor, yield_pct, spread_pct],
        sorted by (date, credit_curve, tenor) — empty frame when no files.
        """
        if files is None:
            assert_credit_curve_converted(self.source_dir)
            files = self.credit_files_all()
        if treasury_files is None:
            treasury_files = self.treasury_files()
        if verbose:
            logger.info(f"    [CREDIT-CURVE] reading {len(files)} credit-curve CSVs "
                        f"+ {len(treasury_files)} treasury CSVs (spread basis)")

        credit_chunks: list[pd.DataFrame] = []
        n_bad = 0
        for path in files:
            parsed = parse_credit_csv_name(os.path.basename(path))
            code = CREDIT_CURVE_CODE.get(parsed[0]) if parsed else None
            if code is None:
                n_bad += 1
                continue
            chunk = self._read_curve_csv(path, curve_code=code)
            if chunk is None or len(chunk) == 0:
                n_bad += 1
                continue
            credit_chunks.append(self._pivot_to_long(chunk, curve_code=code))
        if not credit_chunks:
            return pd.DataFrame()
        credit = _real_concat(credit_chunks, ignore_index=True)
        # Cross-FILE dedupe (keep LAST — the same rule the per-file pivot's
        # aggfunc='last' applies within one file): the site's year endpoint
        # answers out-of-range years with the CURRENT year's workbook
        # (2026-12-15: year=2018/2019 each returned 2026 rows, so three
        # yearly files carried the same dates), and the batch write path
        # assumes one row per (date, credit_curve, tenor) — a duplicate
        # violates pk_debt_credit_curve mid-COPY. Files are sorted paths,
        # so keep='last' is the newest-named file's row.
        credit = credit.drop_duplicates(
            subset=["date", "credit_curve", "tenor"], keep="last",
        ).reset_index(drop=True)

        treas_chunks = []
        for path in treasury_files:
            tchunk = self._read_curve_csv(path, curve_code=None)
            if tchunk is None or len(tchunk) == 0:
                continue
            treas_chunks.append(self._pivot_to_long(tchunk))
        if treas_chunks:
            treas = _real_concat(treas_chunks, ignore_index=True)
            # Same cross-file dedupe as the credit side — the treasury
            # yearly files ride the same endpoint (2026-12-15: the 2018/
            # 2019 treasury files came back carrying 2026 rows), and a
            # duplicate (date, tenor) right key would MULTIPLY the merge's
            # left rows.
            treas = treas.drop_duplicates(
                subset=["date", "tenor"], keep="last",
            ).reset_index(drop=True)
            treas = treas.rename(columns={"yield_pct": "treasury_yield"})
            credit = credit.merge(treas, on=["date", "tenor"], how="left")
            credit["spread_pct"] = credit["yield_pct"] - credit["treasury_yield"]
            credit = credit.drop(columns=["treasury_yield"])
        else:
            if verbose:
                logger.warning("    [CREDIT-CURVE] no treasury source files — spread_pct stays NULL")
            credit["spread_pct"] = np.nan

        credit = self._append_mean_tenors(credit)
        credit = credit.sort_values(["date", "credit_curve", "tenor"]).reset_index(drop=True)
        if start_date:
            credit = credit[credit["date"] >= np.datetime64(start_date, "ns")]
        if end_date:
            credit = credit[credit["date"] <= np.datetime64(end_date, "ns")]

        if verbose:
            if len(credit):
                n_spread = int(credit["spread_pct"].notna().sum())
                logger.info(
                    f"    [CREDIT-CURVE] {len(credit):,} curve-tenor rows, "
                    f"{n_spread:,} with spreads, "
                    f"{py_date_scalar(credit['date'].min())} → {py_date_scalar(credit['date'].max())}"
                )
            else:
                logger.info("    [CREDIT-CURVE] no records in range")
        return credit

    # ------------------------------------------------------------------
    # DB rows + incremental write (per-table KEY grain, not date grain)
    # ------------------------------------------------------------------
    def to_rows(self, df: pd.DataFrame) -> list[dict]:
        """Frame → DB row dicts (one host unwrap at this final boundary;
        dates emit as datetime.date, NaN → None, codes as python ints)."""
        if df is None or len(df) == 0:
            return []
        return records_from_frame(self._host(df), safe_columns(df))

    @staticmethod
    def _host(df: pd.DataFrame) -> pd.DataFrame:
        return df.to_pandas() if hasattr(df, "to_pandas") else df

    @staticmethod
    async def missing_keys(conn) -> set[tuple]:
        """The table's OWN missing-key check — (date, credit_curve, tenor)
        triples present in the source frame but absent from the table.

        The same own-table rule every debt leaf follows
        (builds/bond/incremental.py — a date that rode into
        stats.debt_calendar through another source is no reason to skip
        it); this table's key is the triple, not the date, so a curve
        publishing a new tenor on an old date still backfills.
        Inline SQL = the build's incremental-mechanics exception
        (database/sql_views README: "primary-key / missing-date existence
        checks against the pipeline's own target table")."""
        rows = await conn.fetch(
            "SELECT date, credit_curve, tenor FROM stats.debt_credit_curve"
        )
        return {(r["date"], r["credit_curve"], r["tenor"]) for r in rows}

    @staticmethod
    async def insert_missing(conn, rows: list[dict]) -> tuple[int, int]:
        """COPY-or-upsert rows into stats.debt_credit_curve (PK date +
        credit_curve + tenor), the bulk-write rule intact: the new-date
        tail goes through copy_or_upsert_split_async (chunked COPY +
        throttle); the ≤MAX(date) batch through bulk_upsert_async (the
        $n placeholders sit in the INSERT's target-column positions, so
        PG infers smallint for the code keys and asyncpg encodes the
        python ints directly). ANALYZE afterwards — the date-blind
        series path reads via idx_debt_credit_curve_curve_tenor_date."""
        if not rows:
            return (0, 0)
        from _common.build_commons import copy_or_upsert_split_async
        from _common.db_commons._async_ops import bulk_upsert_async, analyze_tables_async

        rows = sorted(rows, key=lambda r: (r["date"], r["credit_curve"], r["tenor"]))
        max_row = await conn.fetchrow(f'SELECT MAX("date") AS m FROM {TABLE}')
        max_day = max_row["m"] if max_row and max_row["m"] is not None else None
        if max_day is None:
            n_copied, n_up = await copy_or_upsert_split_async(conn, TABLE, rows, KEY_COLUMNS)
        else:
            new_rows = [r for r in rows if r["date"] > max_day]
            old_rows = [r for r in rows if r["date"] <= max_day]
            n_copied, n_up = (0, 0)
            if new_rows:
                n_copied, n_up = await copy_or_upsert_split_async(conn, TABLE, new_rows, KEY_COLUMNS)
            if old_rows:
                n_up += await bulk_upsert_async(conn, TABLE, old_rows, KEY_COLUMNS)
        await analyze_tables_async(conn, [TABLE])
        return (n_copied, n_up)
