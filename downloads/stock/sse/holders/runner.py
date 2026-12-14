"""Download the SSE listed-company top-10 shareholder snapshots (前十大股东).

SSE publishes each stock's CURRENT top-10 shareholders as structured
XBRL-derived JSON on the company-info page's 前十大股东 tab:

    GET https://query.sse.com.cn/commonSoaQuery.do
        ?jsonCallBack=jsonpCallback<N>&isPagination=false
        &sqlId=COMMON_SSE_PL_XBRL_TOP10SHAREHOLDERS&stockId=<bare code>

Rows: ``{REPORT_DATE, NUMBER_END, RATIO, STOCK_ID, NAME}`` in rank order
(1..10) — the LATEST report snapshot only (no history; SZSE's periodic
report PDFs carry the history via the parser). REPORT_DATE is the XBRL
report reference date.

Universe: the IMPORTANT SS stocks (importance rank <= 1), the same
user-directed scope as the SZSE reports sweep. Output JSON payloads land
in temps/sse_stock_holders/<code>.json for builds.financial_report to
ingest alongside the PDF corpus.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

from downloads._common import (
    AntiBotProxy,
    RunStats,
    antibot_config_for,
    build_default_session,
    resolve_out_dir,
    service_urls,
    setup_logger,
    sleep_sec_for,
)
from _common.non_daily_progress import CorpusLedger, RunLedger

SERVICE = "downloads.stock.sse.holders"

URLS = service_urls(SERVICE)
XBRL_TOP10_URL = URLS["xbrl_top10"]
REFERER_PAGE = URLS["referer_page"]

# Inter-request anti-bot sleep — resolved from the service's
# external_request_config JSON row, overridable per-run with --sleep-sec.
SLEEP_SEC = sleep_sec_for(SERVICE)

# query.sse.com.cn JSONP callback (the repo's sse.py convention).
JSONP_CALLBACK = "jQuery1"
_RE_JSONP = re.compile(rf"^{re.escape(JSONP_CALLBACK)}\((.*)\);?\s*$", re.S)

# Skip re-fetching a stock whose payload is younger than this — holder
# snapshots only change when a new periodic report lands (~quarterly).
SKIP_WITHIN_SEC = 30 * 24 * 3600

IMPORTANT_MAX_RANK = 1

logger = setup_logger("sse_stock_holders")


def load_important_ss_stocks(conn) -> List[Tuple[str, str]]:
    """Return ``[(bare_code, name), ...]`` for the IMPORTANT SS stocks.

    Same contract as the SZSE reports universe loader: importance rank
    <= 1, cache-first rank map, names from the latest SS stock_identity
    snapshot, ordered (rank, code).
    """
    from _common.importance import (
        fetch_importance_ranks_or_empty,
        load_importance_ranks_cache,
    )

    ranks: Dict[str, int] = load_importance_ranks_cache() or (
        fetch_importance_ranks_or_empty(conn)
    )
    ranked: List[Tuple[str, int]] = sorted(
        ((code, rank) for code, rank in ranks.items()
         if rank <= IMPORTANT_MAX_RANK and code.endswith(".SS")),
        key=lambda cr: (cr[1], cr[0]),
    )
    if not ranked:
        logger.warning(
            "importance rank map empty (no cache, DB unavailable?) — no "
            "important SS stocks resolved, nothing to sweep",
        )
        return []
    codes = [code for code, _rank in ranked]

    names: Dict[str, str] = {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT MAX(date) FROM stats.stock_identity WHERE exchange = 'SS'"
        )
        latest_id_date = cur.fetchone()[0]
        if latest_id_date is not None:
            cur.execute(
                "SELECT code, name FROM stats.stock_identity "
                "WHERE code = ANY(%s) AND date = %s",
                (codes, latest_id_date),
            )
            names = {code: name or "" for code, name in cur.fetchall()}

    stocks = [(code.split(".")[0], names.get(code, "")) for code in codes]
    logger.info(
        "Loaded %d IMPORTANT SS stocks (importance rank <= %d).",
        len(stocks), IMPORTANT_MAX_RANK,
    )
    return stocks


def _headers() -> Dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": REFERER_PAGE,
    }


def _parse_jsonp(text: str) -> Dict[str, Any]:
    m = _RE_JSONP.match(text.strip())
    if m:
        return json.loads(m.group(1))
    return json.loads(text)


class SseStockHolders:
    """The SSE stock top-10-shareholder download orchestration."""

    def fetch_top10(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
    ) -> Optional[List[Dict[str, Any]]]:
        """Fetch one stock's XBRL top-10 rows (rank order) or None."""
        params = {
            "jsonCallBack": JSONP_CALLBACK,
            "isPagination": "false",
            "sqlId": "COMMON_SSE_PL_XBRL_TOP10SHAREHOLDERS",
            "stockId": code,
            "_": str(int(time.time() * 1000)),
        }
        resp = proxy.get(
            session, XBRL_TOP10_URL,
            params=params,
            headers=_headers(),
            logger=logger,
            log_tag=f"[{code} top10]",
        )
        if resp is None:
            logger.warning("[%s] top10 returned None", code)
            return None
        try:
            payload = _parse_jsonp(resp.text)
        except ValueError:
            logger.warning("[%s] top10: non-JSONP response", code)
            return None
        data = payload.get("pageHelp") or {}
        rows = data.get("data") or []
        if rows and isinstance(rows[0], list):
            rows = rows[0]
        if not rows:
            logger.info("[%s] top10: no rows", code)
            return []
        return rows

    def load_universe(self, codes: Optional[List[str]] = None,
                      max_codes: Optional[int] = None
                      ) -> List[Tuple[str, str]]:
        """The sweep's universe — (bare code, name) pairs: the explicit
        codes (suffix stripped), else the importance-rank <= 1 SS
        stocks. ``max_codes`` keeps the first N (dev/testing). The once
        archive pre-builds it to open ONE ledger over both of its
        corpora."""
        from _common.db_commons import get_db_connection

        if codes is not None:
            universe = [(str(c).split(".")[0], "") for c in codes]
        else:
            with get_db_connection() as conn:
                universe = load_important_ss_stocks(conn)
        if max_codes is not None and max_codes > 0:
            universe = universe[:max_codes]
        return [(str(code).strip(), name) for code, name in universe
                if str(code).strip()]

    def run(
        self,
        *,
        out_root: Optional[str] = None,
        codes: Optional[List[str]] = None,
        max_codes: Optional[int] = None,
        sleep_sec: Optional[float] = None,
        archive: bool = False,
        universe: Optional[List[Tuple[str, str]]] = None,
        ledger: Optional[CorpusLedger] = None,
    ) -> dict:
        """Sweep the important SS stocks' latest top-10 shareholder
        snapshots into temps/sse_stock_holders/<bare>.json payloads.

        archive: the one-shot BACKFILL mode (downloads.reports.sse.
            archive) — the per-code 30-day payload skip is bypassed so
            the sweep re-fetches every code (probed codes with fresh
            payloads included). The default incremental mode keeps the
            skip.
        universe: the (code, name) pairs to sweep, pre-built by the
            caller (:meth:`load_universe` — the once archive opens ONE
            ledger over both of its corpora). None = build it here.
        ledger: an archive's ledger slice to write the boundaries
            into. None = this call opens and finishes its own run.
        """
        out_dir = resolve_out_dir(__file__, "sse_stock_holders", out_root)

        if universe is None:
            universe = self.load_universe(codes=codes, max_codes=max_codes)

        logger.info(
            "Starting SSE stock top-10-holder sweep: %d stocks, "
            "sleep=%.1fs, out=%s",
            len(universe), sleep_sec or SLEEP_SEC, out_dir,
        )

        session = build_default_session()
        if sleep_sec is None:
            sleep_sec = SLEEP_SEC
        proxy = AntiBotProxy(replace(
            antibot_config_for(SERVICE), base_sleep_sec=sleep_sec,
        ))
        stats = RunStats()

        # The chunk ledger (monitor.non_daily_progress) under this
        # service — flat: one chunk per code, its one holder payload. A
        # failed fetch is a failed chunk (retried by the next run); a
        # done one is skipped. An injected ledger (the once archive) is
        # the caller's run: never begun, never closed.
        run = (RunLedger.inject(ledger) if ledger is not None
               else RunLedger.open(
                   SERVICE, "code", [code for (code, _n) in universe if code]))
        corpus = run.corpus

        try:
            for idx, (code, name) in enumerate(universe, 1):
                if not corpus.pending(code):
                    continue
                logger.info("== stock %s (%s) %d/%d ==",
                            code, name or "?", idx, len(universe))
                out_file = out_dir / f"{code}.json"
                fresh = out_file.exists() and \
                    (time.time() - out_file.stat().st_mtime) < SKIP_WITHIN_SEC
                if fresh and not archive:
                    logger.info("[%s] payload %d days old, skipping",
                                code,
                                int((time.time() - out_file.stat().st_mtime) / 86400))
                    stats.skipped_cached += 1
                    corpus.done(code)
                    continue

                corpus.start(code)
                rows = self.fetch_top10(session, proxy, code)
                if rows is None:
                    stats.failed += 1
                    corpus.failed(code, "top10 fetch failed (None response)")
                    continue
                payload = {
                    "code": code,
                    "name": name,
                    "source": "sse_xbrl_top10",
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "holders": rows,
                }
                out_dir.mkdir(parents=True, exist_ok=True)
                out_file.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=1),
                    encoding="utf-8",
                )
                stats.downloaded += 1
                stats.files.append(str(out_file))
                corpus.done(code)
        finally:
            logger.info("SSE stock holders done: %s", stats)
            run.finish(success=stats.failed == 0)
        return {
            "universe": len(universe),
            "written": stats.downloaded,
            "skipped_cached": stats.skipped_cached,
            "failed": stats.failed,
            "out_dir": str(out_dir),
        }
