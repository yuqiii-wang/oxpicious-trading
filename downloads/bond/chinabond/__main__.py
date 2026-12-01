from __future__ import annotations


import logging
import re
import time
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

import requests

from downloads._common import (
    MIN_VALID_BYTES,
    EMPTY_HTML_MAX_BYTES,
    COMMON_BASE_HEADERS,
    DEFAULT_START_DATE,
    DownloadJob,
    AntiBotProxy,
    antibot_config_for,
    service_urls,
    sleep_sec_for,
    setup_logger,
    resolve_out_dir,
    parse_date_window,
    is_valid_file,
    is_error_html,
    safe_write_bytes,
    build_default_session,
    build_day_download_plan,
    build_year_download_plan,
    DayDownloadPlanItem,
    YearDownloadPlanItem,
    RunStats,
    business_days,
    convert_xlsx_to_csv,
)


SERVICE = "downloads.bond.chinabond"

# Endpoint URLs — the service's external_request_config JSON row (urls
# object) is the single source; a missing role raises at the point of use.
URLS = service_urls(SERVICE)
YIELD_MAIN = URLS["yield_main"]
API_QUERY_TREE = URLS["query_tree"]
API_DOWN_BZQX_DETAIL = URLS["down_bzqx_detail"]
API_DOWN_YEAR_BZQX_LIST = URLS["down_year_bzqx_list"]
API_DOWN_YEAR_BZQX = URLS["down_year_bzqx"]

YC_TREASURY_BOND = "treasury_bond"

# Credit curves (2026-11-28) — three iconic grades per family, the ones
# daily credit-spread commentary quotes:
#   中短期票据 AAA / AA＋ / AA          (the generic credit benchmark)
#   城投债       AAA / AA＋ / AA(2)     (AA(2) = ChinaBond's second layer
#                                         INSIDE the AA grade — the weaker half of AA)
#   二级资本债   AAA- / AA＋ / AA       (AAA- 大行, AA＋ 股份行/头部城农商,
#                                         AA 中小行 — where 不赎回 risk starts)
#   同业存单     AAA / AA＋ / AA        (the cash-management 理财 holding)
# curve_key == the static.label_dim 'credit_curve' label (its SMALLINT code
# lives in _common.labels.CREDIT_CURVE_CODE); `label` is the queryTree node
# name VERBATIM — the full-width ＋ (U+FF0B) in AA＋ is the site's own
# character, so label fallback matching must not normalize it.
YC_CREDIT_CURVES: Dict[str, Dict[str, str]] = {
    "mtn_aaa": {
        "label": "中债中短期票据收益率曲线(AAA)",
        "ycDefId": "2c9081880fa9d507010fb8505b393fe7",
        "parent_name": "中债中短期票据曲线",
    },
    "mtn_aa_plus": {
        "label": "中债中短期票据收益率曲线(AA＋)",
        "ycDefId": "2c90818811d3f4ae0111e8b341f560e0",
        "parent_name": "中债中短期票据曲线",
    },
    "mtn_aa": {
        "label": "中债中短期票据收益率曲线(AA)",
        "ycDefId": "2c9081e50a2f9606010a30acdae40176",
        "parent_name": "中债中短期票据曲线",
    },
    "lgbv_aaa": {
        "label": "中债城投债收益率曲线(AAA)",
        "ycDefId": "2c9081e91b55cc84011be3c53b710598",
        "parent_name": "中债城投债曲线",
    },
    "lgbv_aa_plus": {
        "label": "中债城投债收益率曲线(AA＋)",
        "ycDefId": "2c9081e91b55cc84011bd98af3dc1533",
        "parent_name": "中债城投债曲线",
    },
    "lgbv_aa_2": {
        "label": "中债城投债收益率曲线(AA(2))",
        "ycDefId": "2c9081e916d362e1011752fa2d822f6b",
        "parent_name": "中债城投债曲线",
    },
    "t2_aaa_minus": {
        "label": "中债商业银行二级资本债收益率曲线(AAA-)",
        "ycDefId": "8a8b2cee67a9cd3a0167ac48fc234850",
        "parent_name": "中债商业银行债曲线",
    },
    "t2_aa_plus": {
        "label": "中债商业银行二级资本债收益率曲线(AA＋)",
        "ycDefId": "8a8b2cee67a9cd3a0167ac533bc03f4f",
        "parent_name": "中债商业银行债曲线",
    },
    "t2_aa": {
        "label": "中债商业银行二级资本债收益率曲线(AA)",
        "ycDefId": "8a8b2cee67a9cd3a0167ac53aa463f51",
        "parent_name": "中债商业银行债曲线",
    },
    "ncd_aaa": {
        "label": "中债商业银行同业存单收益率曲线(AAA)",
        "ycDefId": "8308218D1D030E0DE0540010E03EE6DA",
        "parent_name": "中债商业银行同业存单曲线",
    },
    "ncd_aa_plus": {
        "label": "中债商业银行同业存单收益率曲线(AA＋)",
        "ycDefId": "8308218DB7D90E0DE0540010E03EE6DA",
        "parent_name": "中债商业银行同业存单曲线",
    },
    "ncd_aa": {
        "label": "中债商业银行同业存单收益率曲线(AA)",
        "ycDefId": "8308218E52AF0E0DE0540010E03EE6DA",
        "parent_name": "中债商业银行同业存单曲线",
    },
}

YC_CFG_BUILTIN: Dict[str, Dict[str, str]] = {
    YC_TREASURY_BOND: {
        "label": "中债国债收益率曲线",
        "ycDefId": "2c9081e50a2f9606010a3068cae70001",
        "parent_name": "中债国债曲线",
    },
    **YC_CREDIT_CURVES,
}

# Anti-bot sleep between requests — resolved from the service's
# external_request_config JSON row (sleep_sec).
SLEEP_SEC = sleep_sec_for(SERVICE)

CHINABOND_HEADERS: Dict[str, str] = dict(COMMON_BASE_HEADERS)
CHINABOND_HEADERS["Referer"] = YIELD_MAIN

RE_YEAR_IN_NAME = re.compile(r"_(\d{4})\.xlsx$")
RE_DATE_IN_NAME = re.compile(r"_(\d{8})\.xlsx$")


for _k in YC_CFG_BUILTIN:
    safe = _k.lower().replace(" ", "_")
    YC_CFG_BUILTIN[_k].setdefault("prefix", f"chinabond_bzqx_{safe}")


logger = setup_logger("chinabond_download")


def build_session() -> requests.Session:
    s = build_default_session()
    s.headers.update(CHINABOND_HEADERS)
    return s


def bootstrap_session(session: requests.Session, proxy: Optional[AntiBotProxy] = None) -> bool:
    if proxy is None:
        proxy = AntiBotProxy(service=SERVICE)
    
    resp = proxy.get(
        session,
        YIELD_MAIN,
        logger=logger,
        log_tag="[bootstrap]",
    )
    if resp is None:
        logger.error("Failed to bootstrap chinabond session: request failed")
        return False
    return True


def fetch_yc_tree(session: requests.Session, proxy: Optional[AntiBotProxy] = None) -> list:
    if proxy is None:
        proxy = AntiBotProxy(service=SERVICE)
    
    resp = proxy.post(
        session,
        API_QUERY_TREE,
        logger=logger,
        log_tag="[fetch-yc-tree]",
    )
    if resp is None:
        logger.warning("Failed to fetch queryTree, using builtin ids: request failed")
        return []

    try:
        return resp.json()
    except ValueError as e:
        logger.warning("Failed to fetch queryTree, using builtin ids: json parse error: %s", e)
        return []


def resolve_yc_defid(session: requests.Session, curve_key: str, proxy: Optional[AntiBotProxy] = None) -> Optional[str]:
    if curve_key in YC_CFG_BUILTIN and YC_CFG_BUILTIN[curve_key].get("ycDefId"):
        return YC_CFG_BUILTIN[curve_key]["ycDefId"]
    tree = fetch_yc_tree(session, proxy)
    if not tree:
        return None
    if curve_key not in YC_CFG_BUILTIN:
        return None
    cfg = YC_CFG_BUILTIN[curve_key]
    target_name = cfg["label"]
    for node in tree:
        if node.get("name") == target_name:
            yid = node.get("id")
            if yid:
                cfg["ycDefId"] = yid
                return yid
    return None


def download_day_bzqx(
    session: requests.Session,
    yc_defid: str,
    work_date: date,
    out_file: Path,
    proxy: Optional[AntiBotProxy] = None,
) -> bool:
    if proxy is None:
        proxy = AntiBotProxy(service=SERVICE)
    
    params = {
        "ycDefIds": yc_defid,
        "zblx": "txy",
        "workTime": work_date.strftime("%Y-%m-%d"),
        "dxbj": "0",
        "qxlx": "0",
        "yqqxN": "N",
        "yqqxK": "K",
        "wrjxCBFlag": "0",
        "locale": "zh_CN",
    }
    tag = f"[day {work_date}]"

    resp = proxy.get(
        session,
        API_DOWN_BZQX_DETAIL,
        params=params,
        logger=logger,
        log_tag=tag,
    )
    if resp is None:
        logger.error("  [day-download-http] %s: request failed", work_date)
        return False

    ctype = resp.headers.get("Content-Type", "")
    if is_error_html(ctype, resp.content, max_html_bytes=EMPTY_HTML_MAX_BYTES):
        logger.warning(
            "  [day-empty] %s (html error page, len=%d), writing empty marker",
            work_date, len(resp.content),
        )
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_bytes(b"")
        return False

    return safe_write_bytes(
        out_file, resp.content,
        min_bytes=MIN_VALID_BYTES, logger=logger, log_tag=tag,
    )


def download_year_bzqx(
    session: requests.Session,
    yc_defid: str,
    year: int,
    out_file: Path,
    proxy: Optional[AntiBotProxy] = None,
) -> bool:
    if proxy is None:
        proxy = AntiBotProxy(service=SERVICE)
    
    params = (
        f"year={year}&&wrjxCBFlag=0&&zblx=txy&&"
        f"ycDefId={yc_defid}&&locale=zh_CN"
    )
    url = API_DOWN_YEAR_BZQX + "?" + params
    tag = f"[year {year}]"

    resp = proxy.get(
        session,
        url,
        logger=logger,
        log_tag=tag,
    )
    if resp is None:
        logger.error("  [year-download-http] %d: request failed", year)
        return False

    ctype = resp.headers.get("Content-Type", "")
    if is_error_html(ctype, resp.content, max_html_bytes=EMPTY_HTML_MAX_BYTES):
        logger.warning(
            "  [year-empty] %d (html error page, len=%d), writing empty marker",
            year, len(resp.content),
        )
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_bytes(b"")
        return False

    return safe_write_bytes(
        out_file, resp.content,
        min_bytes=MIN_VALID_BYTES, logger=logger, log_tag=tag,
    )


def _year_filename(curve_key: str, year: int) -> str:
    prefix = YC_CFG_BUILTIN[curve_key].get("prefix") or "chinabond_bzqx_year"
    return f"{prefix}_{year}.xlsx"


def _day_filename(curve_key: str, d: date) -> str:
    prefix = YC_CFG_BUILTIN[curve_key].get("prefix") or "chinabond_bzqx_day"
    return f"{prefix}_{d.strftime('%Y%m%d')}.xlsx"


class ChinabondDownload(DownloadJob):
    """DownloadJob for the chinabond (中债) yield-curve xlsx fetch cycle.

    The former module-level ``download_chinabond`` orchestrator became a
    method; the session/fetch/plan helpers and constants above stay
    module-level. Scheduled runs use the default year mode with no CLI
    arguments (the old main had none)."""

    component = "chinabond_download"

    def download_chinabond(
        self,
        *,
        out_root: Optional[str] = None,
        mode: str = "year",
        start_date: Optional[str] = DEFAULT_START_DATE,
        end_date: Optional[str] = None,
        lookback_years: int = 3,
        curve_keys: Optional[List[str]] = None,
        sleep_sec: Optional[float] = None,
        db_table: str = "stats.debt_calendar",
    ) -> dict:
        """Former module-level orchestrator — moved verbatim into the job
        class; ``run()`` calls it and logs the returned summary dict."""
        out_dir = resolve_out_dir(str(Path(__file__).resolve()), "chinabond", out_root)

        if mode not in ("year", "day"):
            raise ValueError(f"mode must be 'year' or 'day', got: {mode}")

        if curve_keys is None:
            curve_keys = list(YC_CFG_BUILTIN)
        for k in curve_keys:
            if k not in YC_CFG_BUILTIN:
                raise ValueError(
                    f"Unknown curve_key: {k}. Valid: {list(YC_CFG_BUILTIN.keys())}"
                )

        today = date.today()
        _start, _end = parse_date_window(
            end_date=end_date,
            start_date=start_date,
            lookback_years=lookback_years,
        )

        logger.info(
            "Starting chinabond download: mode=%s window=%s->%s (lookback=%dy) "
            "curves=%s out=%s",
            mode, _start, _end, lookback_years, curve_keys, out_dir,
        )

        session = build_session()

        # Pacing from the service's external_request_config JSON row (sleep_sec,
        # sleep_jitter, timeouts, anti-bot toggles); an explicit sleep_sec
        # argument overrides the row's base sleep only.
        if sleep_sec is None:
            sleep_sec = SLEEP_SEC
        proxy = AntiBotProxy(replace(
            antibot_config_for(SERVICE), base_sleep_sec=sleep_sec,
        ))

        if not bootstrap_session(session, proxy):
            return {"error": "bootstrap failed", "out_dir": str(out_dir)}

        stats = RunStats()

        try:
            for ck in curve_keys:
                if proxy.is_blocked(YIELD_MAIN):
                    logger.warning("  [host-blocked] yield.chinabond.com.cn is blocked, skipping %s", ck)
                    stats.failed += 1
                    continue

                yc_defid = resolve_yc_defid(session, ck, proxy)
                if not yc_defid:
                    logger.error(
                        "[%s] cannot resolve ycDefId, skipping curve", ck,
                    )
                    stats.failed += 1
                    continue
                cfg = YC_CFG_BUILTIN[ck]
                logger.info(
                    "== Curve %s (%s) ycDefId=%s ==", ck, cfg["label"], yc_defid,
                )

                if mode == "year":
                    always_refresh: set = set()
                    if _end.year == today.year:
                        always_refresh = {today.year}
                        logger.info(
                            "  Will re-download partial current year %d even if cached",
                            today.year,
                        )

                    year_plan = build_year_download_plan(
                        out_dir=out_dir,
                        start_date=_start,
                        end_date=_end,
                        type_configs={ck: {"prefix": cfg["prefix"]}},
                        min_bytes=MIN_VALID_BYTES,
                        always_refresh_years=always_refresh,
                        ext_glob="*.xlsx",
                        db_table=db_table,
                    )
                    stats.skipped_cached += year_plan.present_count

                    yitem: YearDownloadPlanItem
                    for yitem in year_plan.items:
                        if proxy.is_blocked(YIELD_MAIN):
                            logger.warning("  [host-blocked] yield.chinabond.com.cn blocked, skipping remaining years")
                            stats.failed += len(year_plan.items) - year_plan.items.index(yitem)
                            break

                        fpath = out_dir / _year_filename(ck, yitem.year)
                        # Skip years previously confirmed to have no data (empty marker),
                        # unless this is an always-refresh (current) year
                        if yitem.year not in always_refresh and fpath.exists() and not is_valid_file(fpath, min_bytes=MIN_VALID_BYTES):
                            stats.empty += 1
                            continue
                        ok = download_year_bzqx(session, yc_defid, yitem.year, fpath, proxy)
                        if ok:
                            if is_valid_file(fpath, min_bytes=MIN_VALID_BYTES):
                                stats.files.append(str(fpath))
                                # Canonical CSV next to every xlsx — builds read
                                # CSV ONLY (missing csv = downloads bug).
                                convert_xlsx_to_csv(fpath, logger=logger, log_tag=str(yitem.year))
                            stats.downloaded += 1
                        else:
                            if is_valid_file(fpath, min_bytes=MIN_VALID_BYTES):
                                stats.skipped_cached += 1
                            else:
                                stats.empty += 1
                        # Auto-sleep is handled by proxy.get() inside download_year_bzqx

                else:
                    type_cfg = {ck: {"prefix": cfg["prefix"]}}
                    day_plan = build_day_download_plan(
                        out_dir=out_dir,
                        start_date=_start,
                        end_date=_end,
                        type_configs=type_cfg,
                        min_bytes=MIN_VALID_BYTES,
                        weekdays_only=True,
                        sort_newest_first=False,
                        ext_glob="*.xlsx",
                        db_table=db_table,
                    )
                    stats.skipped_cached += day_plan.present_count
                    logger.info(
                        "  [%s] %s", ck, day_plan.summary_str(),
                    )

                    ditem: DayDownloadPlanItem
                    for ditem in day_plan.items:
                        if proxy.is_blocked(YIELD_MAIN):
                            logger.warning("  [host-blocked] yield.chinabond.com.cn blocked, skipping remaining days")
                            stats.failed += len(day_plan.items) - day_plan.items.index(ditem)
                            break

                        fpath = out_dir / _day_filename(ck, ditem.day)
                        # Skip dates previously confirmed to have no data (empty marker)
                        if fpath.exists() and not is_valid_file(fpath, min_bytes=MIN_VALID_BYTES):
                            stats.empty += 1
                            continue
                        ok = download_day_bzqx(session, yc_defid, ditem.day, fpath, proxy)
                        if ok:
                            if is_valid_file(fpath, min_bytes=MIN_VALID_BYTES):
                                stats.files.append(str(fpath))
                                # Canonical CSV next to every xlsx — builds read
                                # CSV ONLY (missing csv = downloads bug).
                                convert_xlsx_to_csv(fpath, logger=logger, log_tag=str(ditem.day))
                            stats.downloaded += 1
                        else:
                            if is_valid_file(fpath, min_bytes=MIN_VALID_BYTES):
                                stats.skipped_cached += 1
                            else:
                                stats.empty += 1
                        # Auto-sleep is handled by proxy.get() inside download_day_bzqx

        except KeyboardInterrupt:
            logger.warning("Interrupted by user")

        summary = stats.to_dict(
            mode=mode,
            out_dir=str(out_dir),
            start_date=str(_start),
            end_date=str(_end),
            curve_keys=curve_keys,
        )
        logger.info(
            "Done chinabond mode=%s. downloaded=%d skipped(cached)=%d failed=%d empty=%d out=%s",
            mode, stats.downloaded, stats.skipped_cached, stats.failed, stats.empty, out_dir,
        )
        return summary

    def run(self) -> None:
        """One fetch cycle (the former __main__ body verbatim)."""
        logger.info(self.download_chinabond())


if __name__ == "__main__":
    ChinabondDownload().execute()
