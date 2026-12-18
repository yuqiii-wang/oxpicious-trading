"""builds.financial_report — periodic-report parser entry point
(holders + stock-report dividend facts).

    python -m builds.financial_report                 # incremental (missing reports only)
    python -m builds.financial_report --force         # purge + re-parse the whole corpus
    python -m builds.financial_report --codes 000002.SZ 510300   # narrow to codes
    python -m builds.financial_report --date 2026-09-30          # one period end only
    python -m builds.financial_report --no-llm        # keyword pass only
    python -m builds.financial_report --reclassify    # re-derive every stored holder type
    python -m builds.financial_report --archive       # full inventory-vs-DB repair

With --archive (user-directed 2026-12-16, _common.archive_compare): the
discovered report inventory is key-compared against BOTH targets over
the FULL history — a report is re-parsed when its (code, report_date)
pair is missing from stats.sec_holder_positions (holder-capable kinds)
or from stats.stock_report_dividends (the stock H1/FY kinds that carry
the dividend section). The compare is KEY-GRAIN on purpose: the rows
are pdf-extracted and registry-resolved, so a value comparison has no
stable staged numeric to judge — the report re-parses whole instead.
DB-only pairs are reported by the plans, never deleted. --codes /
--date scope the inventory as in any other run; --date/--force stay
mutually exclusive with --archive (validated centrally).

Loads stats.sec_holder_positions (+ the stats.sec_holders entity
registry) and stats.stock_report_dividends (the stock reports' 分红
facts: plan / implementation / annual summary) from FIVE downloaded
corpora (builds/financial_report/paths.py):

  · temps/szse_stock_reports/<code>/<code>_<TAG>.pdf — stock 前十名股东
    (every period: Q1 / H1 / Q3 / FY reports all print the holder
    tables; the 分红 section is H1 / FY only)
  · temps/sse_stock_holders/<code>.json — the SSE structured XBRL top-10
  · temps/sse_stock_reports/<code>/<code>_<TAG>.pdf — same, SSE side
    (crawled since 2026-12-13; the acw challenge is solved by the
    downloader)
  · temps/szse_etf_reports/<code>/<code>_<TAG>.pdf — fund 前十名持有人
    (FY and H1 reports carry it; quarterlies never)
  · temps/sse_fund_reports/<code>/<code>_<TAG>.pdf — same, SSE side

Per report: the .md the OWNING DOWNLOADER produced beside the PDF
(PDF→Markdown conversion lives in the download tier — the shared
``_common.pdf_to_md`` package, re-exported by
downloads/_common/pdf_to_md.py; the build never converts) →
table-pass extraction (stock reports table-first: every holder-table
header row starts a table, the table's own header names its list; fund
reports by heading marker) → when a report of a kind that carries a
holder table yields NO row, the LLM-locate fallback (heading outline →
the model picks the section; strict-JSON row extraction; one retry;
fail-soft). Rows
materialize through the holder registry (name-as-id matching) into the
DB writers of upsert.py; the holder TYPE is never decided in Python —
it is the verdict of the JSON rule
database/sec_statics/holder_type_rules.json, re-derived for every holder
the run wrote by the closing type pass (reclassify.py). ``--reclassify``
runs that pass alone over the WHOLE registry (+ the position-row mirror):
the mode to trigger after the rule file changed — it parses no report.
Registry rows no position row references are pruned after the position
write (a holder exists because a holder list names it).

Code format follows sec_classification: ETF bare 6-digit, stock WITH
suffix (.SZ / .SS — implied by the source dir). The ``--codes`` scope is
ALWAYS a passed argument; without it every downloaded report is in
scope (the corpus is the universe — data-defined, never a hardcoded
list).
"""
from __future__ import annotations

import datetime
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from _common.data_build import DataBuild
from _common.log_setup import setup_logging
from _common.sql_views import render_sql_view

logger = setup_logging("financial_report")

from builds.financial_report.extractors import (  # noqa: E402
    DividendExtractor, HolderExtractor,
)
from builds.financial_report.holder_registry import (  # noqa: E402
    HolderRegistry,
)
from builds.financial_report.reclassify import (  # noqa: E402
    HolderReclassifier,
)
from builds.financial_report.models import (  # noqa: E402
    HolderRow, ParsedReport, StockReportDividendRow,
)
from builds.financial_report.paths import (  # noqa: E402
    SOURCE_DIRS, STOCK_SUFFIX_BY_SOURCE,
)
from builds.financial_report.upsert import (  # noqa: E402
    DividendUpsert, HolderUpsert,
)
from database.sec_statics.holder_type_rules_store import (  # noqa: E402
    HolderTypeRuleSet, load_holder_type_rules,
)

# label_dim 'sec_type'
SEC_TYPE_ETF = 0
SEC_TYPE_STOCK = 2
SOURCE_BY_SEC_TYPE = {
    "szse_stock_reports": SEC_TYPE_STOCK,
    "sse_stock_holders": SEC_TYPE_STOCK,
    "sse_stock_reports": SEC_TYPE_STOCK,
    "szse_etf_reports": SEC_TYPE_ETF,
    "sse_etf_reports": SEC_TYPE_ETF,
}
STOCK_SOURCES = ("szse_stock_reports", "sse_stock_holders",
                 "sse_stock_reports")
# which report PERIODS (the file tag's suffix) carry each table — measured
# over the corpora on 2026-12-06: every stock period prints the 前十名股东
# tables, the fund 前十名基金份额持有人 list sits in FY and H1, and the
# stock 分红 section in H1 / FY only
STOCK_HOLDER_PERIODS = frozenset({"Q1", "H1", "Q3", "FY"})
FUND_HOLDER_PERIODS = frozenset({"H1", "FY"})
DIVIDEND_PERIODS = frozenset({"H1", "FY"})
# corpus source dir → the dividends table's source value (the
# chk_stock_report_dividends_source label contract); the SZSE and SSE
# stock corpora carry the dividend sections (the SSE side joined
# 2026-12-13 with the sse_stock_reports corpus)
DIVIDEND_SOURCE_BY_SOURCE = {
    "szse_stock_reports": "SZSE_STOCK",
    "sse_stock_reports": "SSE_STOCK",
}
# the fold-able fact fields (identity + provenance columns excluded)
_DIVIDEND_FACT_FIELDS = (
    "per_10_cash", "bonus_shares_per_10", "conversion_per_10",
    "total_cash", "payout_ratio_pct", "record_date", "ex_date",
    "pay_date")
MIN_PDF_BYTES = 10_000  # 0-byte markers / stub PDFs skip parsing

_RE_PDF_NAME = re.compile(r"^\d{6}_(\d{4}(?:Q1|H1|Q3|FY))\.pdf$")
_RE_JSON_NAME = re.compile(r"^(\d{6})\.json$")


class FinancialReportBuild(DataBuild):
    """``python -m builds.financial_report`` — holder tables from report PDFs."""

    title = "BUILD FINANCIAL REPORT  ·  holder tables (前十大股东/份额持有人)"
    component = "financial_report"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_date_arg(parser)
        # --archive (user-directed 2026-12-16): the repair run mode — its
        # --force/--date conflicts are validated centrally in
        # DataPipeline.parse_argv.
        self.add_archive_arg(parser)
        parser.add_argument("--codes", nargs="+", default=None,
                            help="Process only these codes (bare or suffixed). "
                                 "Default: every downloaded report in scope.")
        parser.add_argument("--no-llm", action="store_true", default=False,
                            help="Disable the LLM-locate fallback (keyword "
                                 "pass only).")
        parser.add_argument("--reclassify", action="store_true", default=False,
                            help="Re-derive EVERY stored holder's type / "
                                 "sub_type from database/sec_statics/"
                                 "holder_type_rules.json and mirror them "
                                 "onto the position rows; parses no report "
                                 "(the --codes / --date / --force scope is "
                                 "ignored). Run after the rule file changed.")

    def apply_args(self) -> None:
        self.forced_date = self.apply_date_force_args()
        # Bare-code scope set (suffix stripped; the source dir re-applies
        # the stock suffix).
        self.codes = (
            {c.split(".")[0] for c in self.args.codes}
            if self.args.codes else None
        )
        if self.forced_date is not None:
            logger.info(f"[DATE MODE] Forced single-period build: "
                        f"{self.forced_date}")

    def header_fields(self) -> dict:
        from _common.build_commons import TODAY_STR

        mode = ("RECLASSIFY (holder types from the JSON rule, no parse)"
                if self.args.reclassify else
                "FORCE (purge + re-parse)" if self.args.force else
                "ARCHIVE (full inventory-vs-DB comparison)"
                if self.args.archive else
                f"DATE MODE ({self.forced_date})" if self.forced_date else
                "incremental (missing reports)")
        return {
            "Sources": ", ".join(SOURCE_DIRS.keys()),
            "Today": TODAY_STR,
            "Mode": mode,
            "Holder type rule": "database/sec_statics/holder_type_rules.json",
            "LLM fallback": "off" if self.args.no_llm else "on (fail-soft)",
        }

    # ------------------------------------------------------------------
    # corpus discovery
    # ------------------------------------------------------------------

    def discover_reports(self) -> List[Dict[str, Any]]:
        """Walk the source dirs → report descriptors.

        Each descriptor: {source, code (DB format), bare, tag, path}.
        JSON payloads are their own descriptors (tag=None).
        """
        out: List[Dict[str, Any]] = []
        for source, base in SOURCE_DIRS.items():
            if not base.is_dir():
                logger.info(f"[scan] {source}: dir missing, skipped")
                continue
            if source == "sse_stock_holders":
                # Flat corpus: one <code>.json payload per stock.
                for f in sorted(base.iterdir()):
                    m = _RE_JSON_NAME.match(f.name)
                    if not m or f.stat().st_size == 0:
                        continue
                    bare = m.group(1)
                    if self.codes is not None and bare not in self.codes:
                        continue
                    out.append({
                        "source": source, "bare": bare,
                        "code": f"{bare}.SS", "tag": None, "path": f,
                    })
                continue
            for child in sorted(base.iterdir()):
                if not child.is_dir():
                    continue
                bare = child.name
                if self.codes is not None and bare not in self.codes:
                    continue
                suffix = STOCK_SUFFIX_BY_SOURCE.get(source, "")
                for f in sorted(child.iterdir()):
                    m = _RE_PDF_NAME.match(f.name)
                    if not m or f.stat().st_size < MIN_PDF_BYTES:
                        continue
                    tag = m.group(1)
                    out.append({
                        "source": source, "bare": bare,
                        "code": f"{bare}{suffix}" if suffix else bare,
                        "tag": tag, "path": f,
                    })
        n_by_source: Dict[str, int] = {}
        for d in out:
            n_by_source[d["source"]] = n_by_source.get(d["source"], 0) + 1
        logger.info(f"[scan] {len(out)} reports in scope: {n_by_source}")
        return out

    # ------------------------------------------------------------------
    # parsing
    # ------------------------------------------------------------------

    @staticmethod
    def _period_of(tag: Optional[str]) -> Optional[str]:
        """The PERIOD suffix of a report file tag (``2024FY`` → ``FY``) —
        what the per-kind table gates key on. None for the JSON payloads
        (no tag: their date sits inside)."""
        if tag is None:
            return None
        m = re.match(r"^\d{4}(Q1|H1|Q3|FY)$", tag)
        return m.group(1) if m else tag

    @classmethod
    def _carries_holder_table(cls, source: str, tag: Optional[str]) -> bool:
        """Does this report KIND carry a holder table? Gates the LLM
        fallback only (the table pass reads every report): a report of a
        kind that carries one and yielded no row gets the locate pass; a
        kind that never carries one does not."""
        period = cls._period_of(tag)
        if period is None:
            return True
        periods = (STOCK_HOLDER_PERIODS if source in STOCK_SOURCES
                   else FUND_HOLDER_PERIODS)
        return period in periods

    @classmethod
    def _carries_dividend_section(cls, tag: Optional[str]) -> bool:
        """Does this report kind carry the 分红 section? Gates the
        dividend pass: stock H1 / FY only (the quarterlies carry no
        dividend section)."""
        return cls._period_of(tag) in DIVIDEND_PERIODS

    def parse_report(
        self,
        desc: Dict[str, Any],
        extractor: HolderExtractor,
        llm_locator,
    ) -> ParsedReport:
        """One report descriptor → ParsedReport (keyword pass + optional
        LLM fallback). Reads the .md the OWNING DOWNLOADER wrote beside
        the PDF (conversion lives in the download tier — a missing .md
        skips the report with a note; repair = re-run the downloader)."""
        source, code = desc["source"], desc["code"]
        if source == "sse_stock_holders":
            payload = json.loads(desc["path"].read_text(encoding="utf-8"))
            rows = extractor.parse_sse_payload(code, payload)
            return ParsedReport(
                code=code,
                report_date=rows[0].report_date if rows
                else extractor._parse_date(str(payload.get("fetched_at") or ""))
                or datetime.date.today(),
                source=source,
                rows=rows,
                note=f"{len(rows)} structured rows",
            )
        tag = desc["tag"]
        report_date = extractor.report_date_from_tag(tag)
        if report_date is None:
            return ParsedReport(
                code=code, report_date=datetime.date.today(),
                source=source, note=f"unparseable tag {tag}",
            )
        md_path = desc["path"].with_suffix(".md")
        if not md_path.exists():
            return ParsedReport(
                code=code, report_date=report_date, source=source,
                note="md not converted — re-run the owning downloader",
            )
        md = md_path.read_text(encoding="utf-8")
        div_rows: List[StockReportDividendRow] = []
        if source in STOCK_SOURCES:
            # stock reports (SZSE + SSE; the SSE JSON payloads returned
            # earlier): stock-shaped holder tables + the H1/FY dividend
            # sections
            rows = extractor.parse_stock_md(code, report_date, md)
            if tag is not None and self._carries_dividend_section(tag):
                # H1/FY only (quarterlies carry no dividend section)
                div_rows = DividendExtractor().parse_stock_dividends_md(
                    code, tag, md)
        else:
            rows = extractor.parse_fund_md(code, report_date, md)
        note = f"{len(rows)} rows"
        if div_rows:
            note += f", {len(div_rows)} dividend facts"
        needs_llm = (
            not rows and self._carries_holder_table(source, tag)
            and not self.args.no_llm
        )
        return ParsedReport(
            code=code, report_date=report_date, source=source,
            rows=rows, dividend_rows=div_rows,
            needs_llm_fallback=needs_llm, note=note,
            md_headings=_outline(md) if needs_llm else [],
            md_path=str(md_path) if needs_llm else None,
        )

    # ------------------------------------------------------------------
    # run
    # ------------------------------------------------------------------

    async def run(self) -> None:
        # The holder-type rule loads before any DB work: a missing or
        # malformed rule file must fail the run here, not half-way.
        rule_set = load_holder_type_rules()
        if self.args.reclassify:
            await self._reclassify_all(rule_set)
            return

        # --- 1. Discover the corpus ---
        logger.info("\n[1/5] Scanning the downloaded report corpora …")
        reports = self.discover_reports()
        if not reports:
            logger.warning("[scan] nothing in scope — run the holders "
                           "downloaders first (Phase 2 services).")
            return

        # --- 2. Connect + incremental skip set ---
        logger.info("\n[2/5] Connecting to database …")
        conn = await self.connect_db()
        upsert = HolderUpsert(conn)
        dividend_upsert = DividendUpsert(conn)
        try:
            # The known holder names vouch for the wrapped name lines of
            # the reports parsed below (HolderExtractor) — read BEFORE a
            # --force purge empties the position rows they are counted
            # over: the state the previous build left is what vouches.
            known_names = await upsert.load_known_names()
            logger.info(f"[known] {len(known_names)} holder names vouch "
                        "for wrapped name lines")
            existing_pairs: set = set()
            archive_missing: set = set()
            if self.args.archive:
                # --archive (user-directed 2026-12-16): the discovered report
                # inventory is key-compared against BOTH targets over the
                # FULL history — a report re-parses when its (code,
                # report_date) pair is missing from sec_holder_positions
                # (holder-capable kinds) OR from stock_report_dividends
                # (the stock H1/FY kinds). KEY-GRAIN by design: the rows are
                # pdf-extracted + registry-resolved — no staged numeric
                # survives to value-compare, so a gap re-parses the report
                # whole through the normal upsert path. DB-only pairs are
                # reported by the plans, never deleted. --codes already
                # narrowed the inventory at discovery (the corpus is the
                # universe — nothing else to bind).
                import pandas as pd
                from _common.archive_compare import (
                    ArchiveComparison,
                    CallableSourceAdapter,
                )

                holder_items: List[Tuple[Any, str]] = []
                dividend_items: List[Tuple[Any, str]] = []
                for d in reports:
                    rd = self._report_date_of(d)
                    if rd is None:
                        continue  # JSON payload — its date lives inside
                    if self._carries_holder_table(d["source"], d["tag"]):
                        holder_items.append((rd, d["code"]))
                    if (d["source"] in DIVIDEND_SOURCE_BY_SOURCE
                            and self._carries_dividend_section(d["tag"])):
                        dividend_items.append((rd, d["code"]))
                logger.info("[archive] comparing the report inventory vs "
                            "sec_holder_positions / stock_report_dividends "
                            "over the FULL history "
                            f"({len(holder_items)} holder-capable, "
                            f"{len(dividend_items)} dividend-capable "
                            "reports)…")
                for label, items, target in (
                    ("holder inventory", holder_items,
                     "stats.sec_holder_positions"),
                    ("dividend inventory", dividend_items,
                     "stats.stock_report_dividends"),
                ):
                    frame = pd.DataFrame(
                        {"report_date": [i[0] for i in items],
                         "code": [i[1] for i in items]})
                    comparison = ArchiveComparison(
                        source=CallableSourceAdapter(
                            loader=lambda f=frame: f,
                            key_cols=("report_date", "code"),
                            # the inventory frame keys on report_date, not
                            # the adapter's "date" default (2026-12-17:
                            # KeyError 'date' at _normalize_source_frame;
                            # both targets' date column is report_date too)
                            date_col="report_date",
                            value_cols=(),
                            label=label,
                        ),
                        target_table=target,
                        conn=conn,
                        logger=logger,
                    )
                    await comparison.run()
                    archive_missing |= {
                        (code, d)
                        for code, dates
                        in comparison.missing_dates_by_scope().items()
                        for d in dates
                    }
            elif not self.args.force:
                existing_pairs = await upsert.existing_report_dates()
                n = len(existing_pairs)
                logger.info(f"[DB] {n} (code, report_date) pairs already loaded")
                dividend_pairs = await dividend_upsert.existing_report_dates()
                existing_pairs |= dividend_pairs
                logger.info(f"[DB] +{len(dividend_pairs)} dividend "
                            "pairs in the skip set")
            else:
                sources = sorted({d["source"] for d in reports})
                scope_codes = sorted({d["code"] for d in reports})
                n_purged = await upsert.purge_scope(sources, codes=scope_codes)
                n_div_purged = await dividend_upsert.purge_scope(
                    sorted(DIVIDEND_SOURCE_BY_SOURCE.values()),
                    codes=scope_codes)
                logger.info(f"[FORCE] purged sources: {sources} "
                            f"({len(scope_codes)} codes in scope): "
                            f"{n_purged} position rows, "
                            f"{n_div_purged} dividend rows")

            todo: List[Dict[str, Any]] = []
            if self.args.archive:
                for d in reports:
                    rd = self._report_date_of(d)
                    # JSON payloads carry their date inside — always in
                    # scope (cheap; the rows upsert).
                    if rd is None or (d["code"], rd) in archive_missing:
                        todo.append(d)
                logger.info(f"[archive] plan → {len(todo)} reports to "
                            f"re-parse ({len(reports) - len(todo)} pairs "
                            "present in both targets)")
            elif self.forced_date is not None:
                todo = [d for d in reports]
            else:
                for d in reports:
                    rd = self._report_date_of(d)
                    # JSON payloads carry their date inside — always in
                    # scope (cheap; the rows upsert).
                    if rd is None or (d["code"], rd) not in existing_pairs:
                        todo.append(d)
            if self.forced_date is not None:
                import datetime

                todo = [d for d in todo
                        if self._report_date_of(d) == self.forced_date]
            logger.info(f"[plan] {len(todo)} reports to parse "
                        f"({len(reports) - len(todo)} already loaded)")

            # --- 3. Parse (keyword pass; LLM fallback for the misses) ---
            logger.info("\n[3/5] Parsing reports …")
            extractor = HolderExtractor(known_names)
            llm_locator = None if self.args.no_llm else _lazy_locator()
            parsed: List[ParsedReport] = []
            for idx, desc in enumerate(todo, 1):
                if idx % 25 == 1 or idx == len(todo):
                    logger.info(f"  parsing {idx}/{len(todo)}: "
                                f"{desc['code']} {desc['tag'] or ''}")
                try:
                    parsed.append(self.parse_report(desc, extractor, llm_locator))
                except Exception as exc:  # noqa: BLE001 — one bad report
                    logger.warning("[parse] %s %s failed: %s",
                                   desc["code"], desc["tag"], exc)

            # LLM fallback for reports whose expected table was missing.
            if llm_locator is not None:
                misses = [p for p in parsed if p.needs_llm_fallback]
                logger.info(f"[llm] {len(misses)} reports need the "
                            "locate fallback")
                for p in misses:
                    await self._llm_rescue(p, extractor, llm_locator)

            # --- 4. Registry resolution → DB rows ---
            logger.info("\n[4/5] Resolving the holder registry …")
            registry_map = await upsert.load_holder_registry()
            registry = HolderRegistry(rule_set, registry_map)
            sec_names = await self._sec_names(conn)
            position_rows: List[Dict[str, Any]] = []
            holder_rows: Dict[str, Dict[str, Any]] = {}
            # the position table's primary key — one row per (code,
            # report_date, list_type, rank); a repeated key is a parse
            # defect and is logged, never dropped silently
            seen_keys: set = set()
            n_dupes = 0
            for p in parsed:
                sec_name = sec_names.get(p.code)
                for h in p.rows:
                    key = (h.code, h.report_date, h.list_type, h.rank)
                    if key in seen_keys:
                        n_dupes += 1
                        logger.warning(
                            "[resolve] duplicate position key %s %s L%s #%s "
                            "(%s) — the first row kept", *key, p.source)
                        continue
                    seen_keys.add(key)
                    resolved = registry.resolve(
                        h.holder_name, h.holder_nature, sec_name)
                    holder_rows.setdefault(resolved["holder_id"], resolved)
                    position_rows.append({
                        "code": h.code,
                        "sec_type": h.sec_type,
                        "report_date": h.report_date,
                        "list_type": h.list_type,
                        "rank": h.rank,
                        "holder_id": resolved["holder_id"],
                        "holder_name": h.holder_name,
                        "holder_nature": h.holder_nature,
                        "holder_type": resolved["type"],
                        "sub_type": resolved["sub_type"],
                        "is_self": registry.is_self(resolved["holder_id"],
                                                    sec_name),
                        "hold_shares": h.hold_shares,
                        "hold_ratio_pct": h.hold_ratio_pct,
                        "source": p.source,
                    })
            n_self = sum(1 for r in position_rows if r["is_self"])
            logger.info(f"[resolve] {len(position_rows)} position rows, "
                        f"{len(holder_rows)} holder entities "
                        f"({n_self} is_self, {n_dupes} duplicate keys)")

            # The dividend rows materialize straight off the parsed
            # models (no registry pass — the facts are per-code already).
            # One PK can come from SEVERAL reports (the original FY plan
            # + a newer report's 近三年 restatement share
            # (code, year, kind, seq)): fold OLDEST → NEWEST report,
            # non-null wins per field — a newer restatement overwrites
            # conflicting values but never NULLs out the richer original
            # row's facts.
            by_key: Dict[Tuple[str, int, int, int], Dict[str, Any]] = {}
            for p in sorted(parsed, key=lambda r: r.report_date):
                for d in p.dividend_rows:
                    key = (d.code, d.dividend_year, d.kind, d.seq)
                    row = {
                        "code": d.code,
                        "dividend_year": d.dividend_year,
                        "kind": d.kind,
                        "seq": d.seq,
                        "per_10_cash": d.per_10_cash,
                        "bonus_shares_per_10": d.bonus_shares_per_10,
                        "conversion_per_10": d.conversion_per_10,
                        "total_cash": d.total_cash,
                        "payout_ratio_pct": d.payout_ratio_pct,
                        "record_date": d.record_date,
                        "ex_date": d.ex_date,
                        "pay_date": d.pay_date,
                        "source": DIVIDEND_SOURCE_BY_SOURCE[p.source],
                        "report_date": p.report_date,
                    }
                    prev = by_key.get(key)
                    if prev is None:
                        by_key[key] = row
                        continue
                    for field in _DIVIDEND_FACT_FIELDS:
                        if row[field] is not None:
                            prev[field] = row[field]
                    prev["report_date"] = row["report_date"]
            dividend_rows = list(by_key.values())

            # --- 5. Write ---
            logger.info("\n[5/5] Writing …")
            await upsert.write_holders(list(holder_rows.values()))
            await upsert.write_positions(position_rows)
            # The registry is derived from the position rows: drop the
            # holders none of them names (the stale keys a re-keying left
            # behind) BEFORE the type pass reads the natures.
            pruned = await upsert.prune_unreferenced_holders()
            await dividend_upsert.write_dividends(dividend_rows)
            # The closing type pass: the rule takes each holder's WHOLE
            # nature set, which only the stored position rows know — it
            # re-derives exactly the holders this run wrote and mirrors
            # the verdict onto all of their position rows.
            await HolderReclassifier(conn, rule_set).run(
                sorted({r["holder_id"] for r in position_rows}))
            parsed_ok = sum(1 for p in parsed if p.rows)
            logger.info(f"[done] {parsed_ok}/{len(parsed)} reports yielded "
                        f"holder tables; {len(position_rows)} rows, "
                        f"{pruned} stale registry rows pruned, "
                        f"{len(dividend_rows)} dividend rows written")
        finally:
            await conn.close()

    async def _reclassify_all(self, rule_set: HolderTypeRuleSet) -> None:
        """``--reclassify``: the type pass alone, over the whole registry."""
        logger.info("\n[1/2] Connecting to database …")
        conn = await self.connect_db()
        try:
            logger.info("\n[2/2] Re-deriving every holder type from the "
                        "rule file …")
            await HolderReclassifier(conn, rule_set).run()
        finally:
            await conn.close()

    def _report_date_of(self, desc: Dict[str, Any]) -> Optional[Any]:
        if desc["source"] == "sse_stock_holders":
            return None  # date lives inside the payload; never skipped
        return HolderExtractor.report_date_from_tag(desc["tag"])

    async def _sec_names(self, conn) -> Dict[str, str]:
        """{code: short name} for is_self detection (the security's own
        name appearing as its holder)."""
        view = render_sql_view("builds/financial_report/__main__/sec_names")
        rows = await conn.fetch(view.sql)
        return {r["code"]: r["name"] for r in rows}

    async def _llm_rescue(self, parsed: ParsedReport, extractor,
                          locator) -> None:
        """Locate the holder section via the heading outline, re-extract,
        and as a last resort ask the model to structure the rows."""
        from builds.financial_report.llm_locate import section_text_at

        if not parsed.md_headings or not parsed.md_path:
            return
        md = open(parsed.md_path, encoding="utf-8").read()
        idx = await locator.locate_heading(parsed.md_headings)
        if idx is None:
            logger.warning("[llm] %s: no heading located", parsed.code)
            return
        section = section_text_at(md, idx)
        rows = await locator.extract_rows(section)
        if not rows:
            logger.warning("[llm] %s: no rows extracted", parsed.code)
            return
        rd = parsed.report_date
        sec_type = SOURCE_BY_SEC_TYPE[parsed.source]
        list_type = 2 if sec_type == SEC_TYPE_ETF else 0
        parsed.rows = []
        for rank_pos, r in enumerate(rows, start=1):
            name = r.get("name")
            if not name:
                continue
            parsed.rows.append(HolderRow(
                code=parsed.code,
                sec_type=sec_type,
                report_date=rd,
                list_type=list_type,
                rank=rank_pos,
                holder_name=HolderExtractor.normalize_name(str(name)),
                holder_nature=r.get("nature"),
                hold_shares=_to_float(r.get("shares")),
                hold_ratio_pct=_to_float(r.get("ratio")),
            ))
        parsed.note = f"{len(parsed.rows)} rows (llm-located)"
        parsed.needs_llm_fallback = False


def _lazy_locator():
    from builds.financial_report.llm_locate import LlmSectionLocator

    return LlmSectionLocator()


def _outline(md: str) -> List[str]:
    from builds.financial_report.llm_locate import heading_outline

    return heading_outline(md)


def _to_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


if __name__ == "__main__":
    FinancialReportBuild().execute()
