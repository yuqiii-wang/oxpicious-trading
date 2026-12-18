"""Runner for the BSE index daily archive downloader (北证50 + 北证专精特新).

Mirrors ``downloads.index.cnindex.archive.runner`` (same content gate, raw
artifact, append-only merge) against each index's own kline endpoint in
the per-index ``kline_<code>``/``realtime_<code>`` urls roles:

  1. CONTENT gate: skip when the history CSV already covers the newest
     session BSE could have published — time-of-day aware via
     ``expected_publish_session`` (today's session after ~17:00 on a CN
     trading day, else the last completed session).
  2. Fetch the FULL daily kline (single GET), persist it as the raw
     ``{code}_kline.json`` artifact (backoff anchor + re-conversion source).
  3. Drop today's row while the session is still live (the last kline
     record is TODAY mid-session — appending it would freeze a partial-day
     close, because later runs skip once yesterday is present). After
     16:00 the row is final and kept.
  4. Append the dates missing from ``{code}_history.csv`` (append-only;
     ``--force`` rewrites the CSV entirely from the API).

Code motion only (2026-11-07): the former module-level
``download_bse_index_archive`` orchestrator is now the method of the same
name on :class:`BseArchiveRunner` (body verbatim); the shared cnindex
history-CSV helpers and the bjs kline fetchers stay module-level imports.

TREND/ARCHIVE SPLIT (2026-12-17, user-directed "let split archive vs trend
as two processes"): this runner serves BOTH identities — the daily trend
process ``downloads.index.bse`` (new ``downloads/index/bse/__main__.py``)
keeps each session's final row landing, and the once archive process
``downloads.index.bse.archive`` (this package's ``__main__.py``) is the
one-time history seed (the source serves the full series per request, so
seed and refresh are the same fetch — the seed's once window closes on
its first normal exit and the trend keeps it fresh afterwards). Every
per-service lookup (pacing / anti-bot / session-end hour) resolves from
the method's ``service`` argument, never from a module constant.
"""
from __future__ import annotations

import datetime as _dt
import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from _common._holidays_and_weekdays import expected_publish_session
from _common.service_heartbeat import eod_hour_for

from downloads._common import (
    AntiBotProxy,
    RunStats,
    antibot_config_for,
    is_fresh_within,
    resolve_out_dir,
    setup_logger,
    sleep_sec_for,
)
from downloads._common.exchanges.bjs import (
    BSE_INDEX_CODES,
    bse_index_kline_rows,
    fetch_bse_index_kline,
)
# The CSIndex history-CSV contract (schema + append/force/gate helpers) is
# shared with the cnindex archive — reuse, never duplicate.
from downloads.index.cnindex.archive._history import (
    append_missing_rows_to_csv,
    csv_has_date,
    write_full_csv,
)

logger = setup_logger("bse_index_archive")

# Retry backoff when the expected session is still missing (dead feed must
# not re-hit the network on every run). Same value as cnindex.
REFETCH_MIN_INTERVAL_HOURS = 6.0

SERVICE = "downloads.index.bse.archive"


class BseArchiveRunner:
    """Runner for the BSE archive fetch cycle — the former
    ``download_bse_index_archive`` function is the method of the same name
    (same keyword-only signature and body verbatim); state (session /
    proxy / stats) stays per-call locals exactly as before."""

    def download_bse_index_archive(
        self,
        *,
        index_codes: Optional[List[str]] = None,
        force: bool = False,
        sleep_sec: Optional[float] = None,
        service: str = SERVICE,
    ) -> Dict[str, Any]:
        """Refresh the BSE index daily archive CSVs (incremental by default).

        ``service`` names the calling process (``downloads.index.bse`` for
        the daily trend, the archive default for the once seed) — the
        pacing / anti-bot / session-end lookups and the request audit
        attribute to it.
        """
        if index_codes is None:
            index_codes = list(BSE_INDEX_CODES)
        out_dir = resolve_out_dir(str(Path(__file__).resolve()), "bse_index_archive")

        expected_day = expected_publish_session()
        expected_yyyymmdd = expected_day.strftime("%Y%m%d")

        logger.info(
            "Starting BSE index archive download: codes=%s expected session=%s "
            "(force=%s) out=%s",
            index_codes, expected_yyyymmdd, force, out_dir,
        )

        session = requests.Session()
        # Pacing from the calling service's external_request_config JSON row
        # (sleep_sec, sleep_jitter, timeouts, anti-bot toggles — the row keeps
        # the proxy rotation-off); an explicit --sleep-sec overrides the row's
        # base sleep only.
        if sleep_sec is None:
            sleep_sec = sleep_sec_for(service)
        proxy = AntiBotProxy(replace(
            antibot_config_for(service), base_sleep_sec=sleep_sec,
        ))
        # A row dated TODAY is only appended after the session is over (the
        # kline's last record is the live intraday row before close). The
        # boundary lives in the service's service_config ``eod_hour``
        # (2026-12-08 migration of the hardcoded 16 — the source's finality
        # hour, distinct from the 17:00 start_time due boundary) — the
        # literal is the fail-soft fallback.
        session_end_hour = eod_hour_for(service, fallback=16)
        stats = RunStats()

        for code in index_codes:
            name = BSE_INDEX_CODES.get(code, code)
            logger.info("== Index %s (%s) ==", code, name)
            csv_path = out_dir / f"{code}_history.csv"
            raw_path = out_dir / f"{code}_kline.json"

            if not force and csv_has_date(out_dir, code, expected_yyyymmdd):
                logger.info("  [kline] %s: history CSV covers %s, skipping fetch",
                            code, expected_yyyymmdd)
                stats.skipped_cached += 1
                continue
            if not force and is_fresh_within(raw_path,
                                             hours=REFETCH_MIN_INTERVAL_HOURS):
                logger.info("  [kline] %s: missing %s but fetched <%.0fh ago, "
                            "backing off", code, expected_yyyymmdd,
                            REFETCH_MIN_INTERVAL_HOURS)
                stats.skipped_cached += 1
                continue

            records = fetch_bse_index_kline(session, code, proxy=proxy,
                                            service=service)
            if not records:
                logger.warning("  [kline] %s: fetch failed or no records", code)
                stats.failed += 1
                continue

            try:
                raw_path.write_text(
                    json.dumps({"indexCode": code, "indexName": name,
                                "fetched_at": _dt.datetime.now().isoformat(),
                                "records": records}, ensure_ascii=False),
                    encoding="utf-8",
                )
            except OSError as e:
                logger.warning("  [kline] %s: could not save raw json: %s", code, e)

            rows = bse_index_kline_rows(records, code=code, name=name)
            today_iso = _dt.date.today().isoformat()
            if _dt.datetime.now().hour < session_end_hour:
                # Live intraday row — appending it would freeze today's partial
                # close (the gate would then skip tonight's final re-append).
                live_rows = [r for r in rows if r["date"] == today_iso]
                rows = [r for r in rows if r["date"] != today_iso]
                if live_rows:
                    logger.info("  [kline] %s: dropped %d live row(s) for %s "
                                "(before %02d:00)", code, len(live_rows), today_iso,
                                session_end_hour)
            if not rows:
                logger.warning("  [kline] %s: no usable rows after live-row drop",
                               code)
                stats.failed += 1
                continue

            if force:
                n = write_full_csv(rows, csv_path)
                logger.info("  [kline] %s (%s): rewrote %s with %d rows "
                            "(%s ~ %s)", code, name, csv_path.name, n,
                            rows[0]["date"], rows[-1]["date"])
            else:
                n = append_missing_rows_to_csv(rows, csv_path)
                logger.info("  [kline] %s (%s): appended %d new rows to %s "
                            "(api range %s ~ %s)", code, name, n, csv_path.name,
                            rows[0]["date"], rows[-1]["date"])
            stats.downloaded += 1
            stats.files.append(str(csv_path))

        logger.info(
            "Done BSE index archive download. downloaded=%d skipped(cached)=%d "
            "failed=%d out=%s",
            stats.downloaded, stats.skipped_cached, stats.failed, out_dir,
        )
        return stats.to_dict(
            out_dir=str(out_dir),
            index_codes=index_codes,
            start_date="(full history)",
            end_date=expected_yyyymmdd,
        )
