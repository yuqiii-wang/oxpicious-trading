"""Entry point for text.news_text_daily.

Run via ``python -m text.news_text_daily [--force]``.

The daily news-text sentiment panel — text.news_text_daily (DDL:
database/sql/text/news_text_daily.sql). One row per (trading day,
source class): the mean LLM sentiment of the digested articles ABOUT
the market (is_market true, non-fake, non-blocked origin) for the class
(all / social media / official / web), its trailing-60d z, the ewm
halflife-3/10 lines, the day change, and the kw_market tone cross-check
on the all-classes row.

WHAT IT MEASURES (2026-12-12 study on this corpus, 2023+ — every
earlier "validated" reading of the 2026-11 panel failed to reproduce
and was retired):

  * the level is a COINCIDENT reader of the index — same-day r 0.61
    (all classes) / 0.69 (social) with the SSE Composite's return, and
    |r| < 0.05 with the NEXT day's at 1-20d. State, never a direction
    call; about a quarter of its variance echoes the previous days'
    returns;
  * the market link is a SOCIAL-MEDIA link — official text does not
    move with the market (0.02) and the web class barely does (0.14),
    which is why the classes are stored apart;
  * the reading is only as good as the day's sample — same-day r is
    0.02 on days with 1-3 scored articles and ~0.45 from 8.

Orchestration: analysis_daily step, AFTER the news digestion (the
article scores) and text.news_audit (the article-day coverage probe).
Reads text.news ⋈ text.news_digestions ⟈ text.news_providers +
text.news_keyword_audit + text.news_coverage_audit + stats.v_index_daily
(the calendar); index returns and regime flags are deliberately NOT
stored — join stats.v_index_daily on (scope_code, date). --force purges
the market scope and rebuilds it; the legacy scope kinds' rows stay.
"""
from _common.data_pipeline import bootstrap_runtime

# CPU-only pipeline: the frames are text-scale (daily article rows — no
# GPU-width compute), and the nightly chain runs alongside the resident
# local-model host whose VRAM the lexicon pipeline's host-first segmenter
# needs — bootstrap_runtime() would gate on 16 GiB free and lose.
bootstrap_runtime(gpu_mode="off", require_gpu=False)

from _common.log_setup import setup_logging  # noqa: E402

setup_logging("news_text_daily")

from text.news_text_daily.pipeline import NewsTextDailyAnalysis  # noqa: E402

if __name__ == "__main__":
    NewsTextDailyAnalysis().execute()
