"""Download the macro daily bars — SGE gold/silver spot + COMEX/NYMEX
外盘 main continuous + Binance-mirror crypto — the Macro tab's data
source (the package/service name stays the legacy gold_silver identity).

Sources (FULL history per instrument):

  SGE 上海黄金交易所 daily spot bars (POST www.sge.com.cn/graph/Dailyhq,
  body ``instid=<species>``): Au99.99 (人民币金价, CNY/克) and Ag99.99
  (人民币银价, CNY/kg) — OHLC only, no volume. 2 requests.

  sina 外盘期货 daily klines (GlobalFuturesService
  .getGlobalFuturesDailyKLine, akshare futures_foreign_hist_sina's
  endpoint): GC (COMEX gold main continuous), SI (COMEX silver main
  continuous), NG (NYMEX natural gas Henry Hub main continuous) and CL
  (NYMEX WTI crude oil main continuous), USD/ozt / USD/MMBtu / USD/bbl
  — OHLC + volume (0 for most rows). 4 requests.

  Binance public market-data mirror daily klines
  (data-api.binance.vision /api/v3/klines, paginated ~4 pages per
  coin): BTC (Bitcoin, BTCUSDT) and ETH (Ethereum, ETHUSDT) — the USDT
  pair as the USD proxy; OHLC + real volume; the in-progress UTC-day
  bar is dropped (lands with the next run). ~8 requests.

Each run overwrites one full-history CSV per instrument in
``temps/gold_silver/`` (re-runs simply refresh the files; the
incremental/--force semantics live in the ``builds.macro`` upsert):

  sge_au99.99.csv  sge_ag99.99.csv  comex_gc.csv  comex_si.csv
  comex_ng.csv     comex_cl.csv     binance_btc.csv  binance_eth.csv

CSV schema (``date, open, high, low, close, volume`` — one row per
trading day, ascending, dates ISO ``YYYY-MM-DD``):
  * date    — the trading day (ISO; unparseable rows dropped; crypto
    bars are UTC days, 7 days a week)
  * open / high / low / close — floats as published (SGE rows carry the
    wire order (date, open, close, LOW, HIGH) — remapped here)
  * volume  — Binance klines only (real base-asset volume); 0/NULL for
    the sina klines and the SGE spot bars

Anti-bot pacing: the service's external_request_config row sets the
base sleep (30 s) for ALL requests — the ~14-request run walks the
three hosts through the shared AntiBotProxy.

The entry point is the :class:`GoldSilverDownload` DownloadJob.

Usage:
  python -m downloads.macro.gold_silver
  python -m downloads.macro.gold_silver --sleep-sec 10
  python -m downloads.macro.gold_silver --out-root /tmp/alt
"""
from __future__ import annotations

import argparse
from typing import Dict, List, Optional

import pandas as pd

from downloads._common import (
    DownloadJob,
    RunStats,
    build_default_session,
    resolve_out_dir,
    setup_logger,
)
from downloads.macro.gold_silver._endpoints import (
    BINANCE_SYMBOLS,
    CSV_COLUMNS,
    SGE_INSTRUMENTS,
    SINA_SYMBOLS,
    GoldSilverEndpoints,
    binance_klines_to_csv_rows,
    sge_rows_to_csv_rows,
    sina_kline_text_to_csv_rows,
)

logger = setup_logger("macro_gold_silver")

SERVICE = "downloads.macro.gold_silver"

CSV_ENCODING = "utf-8-sig"


class GoldSilverDownload(DownloadJob):
    """DownloadJob for the macro daily fetch cycle — the efunds trend
    shape over ~14 full-history requests across the SGE / sina /
    binance hosts; pacing / out_root stay per-call arguments."""

    description = ("Download SGE Au99.99/Ag99.99 spot bars + sina "
                   "COMEX/NYMEX GC/SI/NG/CL main-continuous daily "
                   "klines + Binance-mirror BTC/ETH daily klines "
                   "(full history per instrument).")
    component = "macro_gold_silver"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--out-root", type=str, default=None,
                            help="Alternative output root directory")
        parser.add_argument("--sleep-sec", type=float, default=None,
                            help="Sleep seconds between requests "
                                 f"(default: external_request_config JSON for {SERVICE})")

    def download_instrument(
        self,
        job: Dict[str, str],
        out_dir,
        session,
        endpoints: GoldSilverEndpoints,
        proxy,
    ) -> Optional[object]:
        """One instrument's fetch + full-history CSV write — the unit the
        daily loop and the once archive
        (``downloads.macro.gold_silver.archive``) share. Returns the
        written path, or None when the source gave no rows (logged).

        The sources serve the FULL inception-to-date series per request
        (no date params), so the file stays the full-history CSV the
        ``builds.macro`` upsert consumes — both halves write the same
        contract; the archive is the once-grind seed, the daily the
        tail refresher."""
        code, stem = job["code"], job["csv_stem"]
        if job["source"] == "sge":
            payload = endpoints.fetch_sge_daily(
                session, proxy, code, SERVICE, logger=logger)
            rows = sge_rows_to_csv_rows(payload) if payload else []
        elif job["source"] == "sina":
            text = endpoints.fetch_sina_kline(
                session, proxy, code, SERVICE, logger=logger)
            rows = sina_kline_text_to_csv_rows(text) if text else []
        else:
            pages = endpoints.fetch_binance_klines(
                session, proxy, job["symbol"], SERVICE, logger=logger)
            rows = binance_klines_to_csv_rows(pages) if pages else []

        if not rows:
            logger.warning("[%s] no rows parsed — %s not written",
                           code, stem)
            return None

        out_path = out_dir / f"{stem}.csv"
        frame = pd.DataFrame(rows, columns=CSV_COLUMNS)
        frame.to_csv(out_path, index=False, encoding=CSV_ENCODING)
        logger.info("[%s] saved %s (%d rows, %s → %s)", code,
                    out_path.name, len(rows), rows[0]["date"],
                    rows[-1]["date"])
        return out_path

    def download_gold_silver(
        self,
        *,
        out_root: Optional[str] = None,
        sleep_sec: Optional[float] = None,
    ) -> Dict[str, object]:
        out_dir = resolve_out_dir("", "gold_silver", out_root)
        session = build_default_session()
        endpoints = GoldSilverEndpoints()
        proxy = endpoints.build_proxy(SERVICE, sleep_sec)
        stats = RunStats()

        jobs: List[Dict[str, str]] = [dict(job) for job in SGE_INSTRUMENTS] \
            + [dict(job) for job in SINA_SYMBOLS] \
            + [dict(job) for job in BINANCE_SYMBOLS]
        for job in jobs:
            out_path = self.download_instrument(
                job, out_dir, session, endpoints, proxy)
            if out_path is None:
                stats.empty += 1
                continue
            stats.downloaded += 1
            stats.files.append(str(out_path))

        if stats.empty:
            logger.warning("[gold_silver] %d instrument(s) produced no rows",
                           stats.empty)
        return stats.to_dict(out_dir=str(out_dir),
                             instruments=len(jobs) - stats.empty)

    def run(self) -> None:
        self.download_gold_silver(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
        )


if __name__ == "__main__":
    GoldSilverDownload().execute()
