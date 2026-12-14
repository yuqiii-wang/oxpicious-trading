"""builds.pboc_stats.csv_converter — the PBoC statistics grid parser.

Turns each source CSV (see paths.py) into the table's month-end records
and assembles them into the build frame. The grids are bilingual,
irregular and transposed — titles, unit rows and footnotes around a
month-token header, items labelled in Chinese + English on one or two
rows, NBSP-padded numbers — a shape ``pandas.read_csv`` cannot type, so
the text is read with Python's ``csv`` module (parsing python-string
grammars host-side is the sanctioned route) and the frame is assembled
column-wise from plain Python lists (the sanctioned small-CSV host
route: <= ~90 month-rows per source). The derived columns are whole-frame
pandas (a hash merge + elementwise arithmetic — GPU under cudf.pandas);
the frame stays cudf-dispatched until the build's ONE host unwrap at row
emission.

Layouts, item matching by Chinese label and the appendix blocks are
specified in table_specs.py. Two source quirks are handled here:

  * October prints as ``2026.1``: month tokens are read in sequence and a
    token that does not advance the previous one is the next month.
  * Numbers carry trailing NBSPs (the reserve tables) or a leading Excel
    text-prefix apostrophe, and the gold weight rides an unlabeled row of
    ``7419万盎司`` cells.
  * A value cell can be ``YYYY.M`` shaped (a gold value of ``3695.82``),
    so a month header is recognized by the month SEQUENCE it reads as,
    never by the token pattern alone.

Derived columns (the sources carry none — the UI stays a pure data
surface), over the FULL history before any row is filtered:

  * ``m0_yoy_pct`` / ``m1_yoy_pct`` / ``m2_yoy_pct`` — level / the level
    twelve months earlier − 1, in %. The M1 base is
    ``m1_comparable_balance`` wherever the PBoC published one for the
    base month (the revised-caliber 2024 balances), else ``m1``: every
    2025 month is measured against the same-caliber 2024 month, so the
    2025-01 redefinition of M1 never reads as a +62% jump.
  * ``overseas_total`` — the four-way sum (NaN unless all four are
    published).
"""
from __future__ import annotations

import calendar
import csv
import datetime
import io
import logging
import re
from pathlib import Path
from typing import Dict, List, Optional, Pattern

import pandas as pd

from builds.pboc_stats.paths import PbocSourceFile
from builds.pboc_stats.table_specs import ColumnSpec, TableSpec, frame_cols

logger = logging.getLogger(__name__)

# A month token: 2026.01 / 2026.1 (October prints without its zero padding)
MONTH_RE = re.compile(r"^(\d{4})\.(\d{1,2})$")
# A plausible publication year — the tables start with 2020 data
_MIN_YEAR, _MAX_YEAR = 1990, 2100
# A clean number after the whitespace / thousands-separator sweep
NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
# Every whitespace kind the sources pad with — ASCII, NBSP, ideographic
_WS_RE = re.compile(r"[\s\u00a0\u3000]+")
# A row-number prefix on an item label: "1." of "1.  外汇储备"
_ROW_NO_RE = re.compile(r"^\d+\.")

#: The money-growth columns and the level each is growth of.
_MONEY_GROWTH: Dict[str, str] = {
    "m0_yoy_pct": "m0", "m1_yoy_pct": "m1", "m2_yoy_pct": "m2",
}

MonthRecord = Dict[str, float]
MonthRecords = Dict[datetime.date, MonthRecord]


def normalize_label(text: str) -> str:
    """A label cell reduced to its comparable form: fullwidth punctuation
    folded to ASCII, every whitespace kind removed."""
    folded = (
        text.replace("\u00a0", "")
        .replace("（", "(")
        .replace("）", ")")
        .replace("，", ",")
        .replace("：", ":")
    )
    return _WS_RE.sub("", folded)


def parse_number(cell: str) -> Optional[float]:
    """A source cell → float, or None when it is blank / not a number. A
    leading apostrophe is Excel's text-cell prefix, not part of the number
    (``'-3.00`` — the 2025 reserve file's May 其他储备资产)."""
    text = _WS_RE.sub("", cell).replace(",", "").lstrip("'")
    if not text or not NUM_RE.match(text):
        return None
    return float(text)


def read_grid(path: str) -> List[List[str]]:
    """A source CSV as a rectangular grid of raw cell strings."""
    raw = Path(path).read_bytes()
    rows: Optional[List[List[str]]] = None
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            rows = list(csv.reader(io.StringIO(raw.decode(encoding))))
            break
        except UnicodeDecodeError:
            continue
    if rows is None:
        rows = list(csv.reader(io.StringIO(raw.decode("latin-1"))))
    width = max((len(r) for r in rows), default=0)
    return [r + [""] * (width - len(r)) for r in rows]


def month_header(row: List[str]) -> List[tuple[int, int, int]]:
    """The (column, year, month) month tokens of a header row.

    The token pattern alone is ambiguous with NUMERIC cells — a gold
    value of ``3695.82`` IS ``YYYY.M`` shaped — so a header row must also
    read as a real month sequence: at least two tokens with a plausible
    year and a 1–12 month, at a CONSTANT column stride (one or two value
    columns per month), advancing by one month each (a token that does
    not advance — October printed as ``2026.1`` — is the next month).
    Anything else is not a header."""
    tokens: List[List[int]] = []
    for j, cell in enumerate(row):
        m = MONTH_RE.match(cell.strip())
        if m:
            year, month = int(m.group(1)), int(m.group(2))
            if _MIN_YEAR <= year <= _MAX_YEAR and 1 <= month <= 12:
                tokens.append([j, year, month])
    if len(tokens) < 2:
        return []
    stride = tokens[1][0] - tokens[0][0]
    if stride < 1 or any(b[0] - a[0] != stride for a, b in zip(tokens, tokens[1:])):
        return []
    for prev, cur in zip(tokens, tokens[1:]):
        expected = (prev[1], prev[2] + 1) if prev[2] < 12 else (prev[1] + 1, 1)
        if (cur[1], cur[2]) != expected:
            if cur[1] == prev[1] and cur[2] <= prev[2]:
                cur[1], cur[2] = expected
            else:
                return []
    return [(t[0], t[1], t[2]) for t in tokens]


def month_end(year: int, month: int) -> datetime.date:
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def _longest_first(specs: tuple[ColumnSpec, ...]) -> List[ColumnSpec]:
    """The labeled specs of a block, longest key first (the unlabeled
    ``<number><suffix>`` specs are matched by their cells instead)."""
    return sorted((s for s in specs if s.key), key=lambda s: len(s.key), reverse=True)


class PbocTableParser:
    """One table's source CSVs → month-end records → the build frame."""

    def __init__(self, spec: TableSpec) -> None:
        self.spec = spec
        # longest key first, per block: 货币和准货币 is tested before 货币,
        # 单位活期存款 before 活期存款, so a longer label never falls to a
        # shorter key — whatever the declaration order
        self._main_label_specs: List[ColumnSpec] = _longest_first(spec.cols)
        self._appendix_label_specs: List[ColumnSpec] = _longest_first(spec.appendix)
        # an unlabeled "<number><suffix>" row: the number precedes the suffix
        self._suffix_specs: List[tuple[ColumnSpec, Pattern[str]]] = [
            (s, re.compile(r"^(\d+(?:\.\d+)?)" + re.escape(s.value_suffix or "") + "$"))
            for s in spec.cols if s.value_suffix
        ]

    # ------------------------------------------------------------------
    # one file
    # ------------------------------------------------------------------
    def parse_file(self, source: PbocSourceFile) -> MonthRecords:
        """Parse the first of the source's CSVs that yields a table.
        Empty when none does (the empty trailing sheets of the older
        multi-sheet workbooks)."""
        for csv_path in source.csv_paths:
            try:
                grid = read_grid(csv_path)
            except (OSError, UnicodeDecodeError, csv.Error) as exc:
                logger.warning("    [%s] cannot read %s: %s",
                               self.spec.slug, Path(csv_path).name, exc)
                continue
            records = (
                self._parse_months_in_rows(grid)
                if self.spec.layout == "months_in_rows"
                else self._parse_months_in_cols(grid)
            )
            # a month-end exists only where the source publishes a value for
            # it — never on a header column that is still blank
            records = {date: values for date, values in records.items() if values}
            if records:
                return records
        return {}

    def _parse_months_in_rows(self, grid: List[List[str]]) -> MonthRecords:
        """afre_flow: one row per month under a 月份 header; one column
        per item, named (Chinese) on the header row."""
        header_idx = next(
            (i for i, row in enumerate(grid)
             if normalize_label(row[0]).startswith("月份")),
            None)
        if header_idx is None:
            return {}
        column_specs: Dict[int, ColumnSpec] = {}
        for j, cell in enumerate(grid[header_idx]):
            if j == 0:
                continue
            key = normalize_label(cell)
            spec = next((s for s in self._main_label_specs if key.startswith(s.key)), None)
            if spec is not None:
                column_specs[j] = spec

        records: MonthRecords = {}
        prev: Optional[tuple[int, int]] = None
        for row in grid[header_idx + 1:]:
            m = MONTH_RE.match(row[0].strip())
            if not m:
                continue
            year, month = int(m.group(1)), int(m.group(2))
            if prev is not None and prev[0] == year and month != prev[1] + 1:
                month = prev[1] + 1
            prev = (year, month)
            values: MonthRecord = {}
            for j, spec in column_specs.items():
                value = self._cell_value(row[j] if j < len(row) else "", spec)
                if value is not None:
                    values[spec.cols[0]] = value
            if values:
                records[month_end(year, month)] = values
        return records

    def _parse_months_in_cols(self, grid: List[List[str]]) -> MonthRecords:
        """Every other table: items on rows under a month-token header.
        A SECOND month-token header further down opens an appendix block
        (parsed with the appendix specs only — a note row labelled like a
        main item must never overwrite a main value)."""
        header_rows = [i for i, row in enumerate(grid) if month_header(row)]
        if not header_rows:
            return {}
        records: MonthRecords = {}
        for block, header_idx in enumerate(header_rows):
            header = month_header(grid[header_idx])
            first_col = header[0][0]
            end = header_rows[block + 1] if block + 1 < len(header_rows) else len(grid)
            # block 0 is the table itself; a later one is an appendix block
            is_main = block == 0
            label_specs = self._main_label_specs if is_main else self._appendix_label_specs
            if not is_main and not label_specs:
                # e.g. the 2022–24 survey files' M0 note block
                logger.debug("    [%s] block %d after the main table has no appendix spec — skipped",
                             self.spec.slug, block)
                continue
            for i in range(header_idx + 1, end):
                row = grid[i]
                label = _ROW_NO_RE.sub("", normalize_label("".join(row[:first_col])))
                spec = self._match(label_specs, label, row, first_col)
                if spec is None:
                    continue
                for col, year, month in header:
                    slot = records.setdefault(month_end(year, month), {})
                    for unit, db_col in enumerate(spec.cols):
                        cell = row[col + unit] if col + unit < len(row) else ""
                        value = self._cell_value(cell, spec)
                        if value is not None:
                            slot[db_col] = value
        return records

    def _match(self, label_specs: List[ColumnSpec], label: str, row: List[str],
               first_col: int) -> Optional[ColumnSpec]:
        """The spec a row belongs to: by its label's longest matching key,
        or — for an unlabeled row of the MAIN block — by its
        ``<number><suffix>`` first cell."""
        if label:
            return next((s for s in label_specs if label.startswith(s.key)), None)
        if first_col >= len(row) or label_specs is not self._main_label_specs:
            return None
        for spec, pattern in self._suffix_specs:
            if pattern.match(_WS_RE.sub("", row[first_col])):
                return spec
        return None

    def _cell_value(self, cell: str, spec: ColumnSpec) -> Optional[float]:
        if spec.value_suffix:
            pattern = next(p for s, p in self._suffix_specs if s is spec)
            m = pattern.match(_WS_RE.sub("", cell))
            return float(m.group(1)) if m else None
        value = parse_number(cell)
        return None if value is None else value * spec.scale

    # ------------------------------------------------------------------
    # the frame
    # ------------------------------------------------------------------
    def load_frame(self, sources: List[PbocSourceFile]) -> Optional[pd.DataFrame]:
        """One frame for the table over the FULL history (every source),
        source columns in declared order + the derived columns. None when
        no source yields a row."""
        merged: MonthRecords = {}
        for source in sorted(sources, key=lambda s: s.year):
            records = self.parse_file(source)
            if not records:
                logger.warning("    [%s] %s: no table found in its CSV(s) — skipped",
                               self.spec.slug, source.origin)
                continue
            dates = sorted(records)
            logger.info("    [%s] %s: %d month(s) %s → %s",
                        self.spec.slug, source.origin, len(records),
                        dates[0].isoformat(), dates[-1].isoformat())
            for date, values in records.items():
                slot = merged.setdefault(date, {})
                clashed = sorted(c for c, v in values.items() if c in slot and slot[c] != v)
                if clashed:
                    logger.warning(
                        "    [%s] %s re-values %s for %s — the later file wins",
                        self.spec.slug, source.origin, ", ".join(clashed), date.isoformat())
                slot.update(values)
        if not merged:
            return None

        dates = sorted(merged)
        records = [merged[d] for d in dates]
        out = pd.DataFrame()
        out["date"] = pd.to_datetime([d.isoformat() for d in dates], format="%Y-%m-%d")
        for col in self.spec.source_cols:
            out[col] = [rec.get(col, float("nan")) for rec in records]
        # unit consolidation (2026-12-09): scale the CNY amount columns to
        # yuan BEFORE the derived columns — overseas_total sums already-
        # scaled components and the YoY % growths are ratios (scale cancels)
        for col, factor in self.spec.yuan_scale_by_col.items():
            out[col] = out[col] * factor
        if self.spec.slug == "overseas_rmb_assets":
            # plain arithmetic: a NaN component makes the total NaN (all
            # four must be published)
            out["overseas_total"] = (out["overseas_equities"] + out["overseas_bonds"]
                                     + out["overseas_loans"] + out["overseas_deposits"])
        if self.spec.slug == "depository_corp_survey":
            for col, series in self._money_growth(out).items():
                out[col] = series
        return out[frame_cols(self.spec)]

    @staticmethod
    def _money_growth(frame: pd.DataFrame) -> Dict[str, pd.Series]:
        """M0 / M1 / M2 year-on-year growth (%): level / the level twelve
        months earlier − 1. The base is aligned by ONE whole-frame hash
        merge on the month ordinal (never a positional shift — a missing
        month would silently misalign it); the M1 base is the PBoC's
        comparable-caliber balance wherever one exists for the base month
        (the 2025 revision — see the module docstring)."""
        with_ym = frame.assign(ym=frame["date"].dt.year * 12 + frame["date"].dt.month)
        base_cols = ["m0", "m1", "m2", "m1_comparable_balance"]
        base = with_ym[["ym", *base_cols]].rename(
            columns={c: c + "_base" for c in base_cols})
        base["ym"] = base["ym"] + 12  # the month t − 12 lands on t
        aligned = with_ym[["ym"]].merge(base, on="ym", how="left")
        m1_base = aligned["m1_comparable_balance_base"].where(
            aligned["m1_comparable_balance_base"].notna(), aligned["m1_base"])
        growth: Dict[str, pd.Series] = {
            col: (frame[level] / aligned[level + "_base"] - 1.0) * 100.0
            for col, level in _MONEY_GROWTH.items() if level != "m1"
        }
        growth["m1_yoy_pct"] = (frame["m1"] / m1_base - 1.0) * 100.0
        return growth
