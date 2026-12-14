"""Entry point for text.news_topics.

Run via ``python -m text.news_topics [--force]``.

The keyword-presence panel per news TOPIC — text.news_topic_presence /
text.news_topic_keywords / text.news_topic_days (DDL: database/sql/text/
news_topic_*.sql). A TOPIC is one category of the seeded keyword
vocabulary (static.keyword_maps — the explicit keyword -> category
map): an industry, a market-state word family or a macro theme. Per
trading day the panel stores how many digested, non-fake,
non-blocked-origin articles mention the topic's keywords, the increment
against the topic's own trailing-60-day baseline (the sqrt-count z), its
share of the day's talk, the trend level and streak, and the up-talk /
down-talk inside the topic's articles; the keyword grain says WHICH
words carried it; the day ledger carries the corpus's attention volume.

WHAT THE INCREMENT MEANS (verified on the built table 2026-12-13,
2020-01-06..2026-12-11, industry topics vs their
stats.industry_basic_stats 'all' composite; 158,334 topic-days):

  * z is a SAME-DAY, MAGNITUDE-ONLY reader of the topic's underlying.
    The industry's average absolute move rises with the increment —
    1.16% below z 1, 1.66% at z 2..3, 2.43% at z >= 3 — and a >= 2% move
    happens 34.2% of the time on a burst day against 13.8% on other
    days; the correlation is with the move's SIZE (r 0.125 with |ret|),
    barely its sign (+0.04 with ret).
  * it carries NO forward relation: a talk-only burst is followed by a
    >= 2% move exactly the base rate (14.0% vs 14.1%). A trending
    reading, never a forecast.
  * the news reacts to the move as much as it accompanies it: on the
    industry's >= 3% move days the topic's share_z averages +0.28
    against -0.01 on quiet days.
  * it differs by industry — 15 of 97 industries correlate above 0.20
    with the move's size (brokers, banks, baijiu, coal, real estate,
    semis), 59 above 0.10, 3 not at all.
  * on burst days the sharp up-talk / down-talk INSIDE the topic's
    articles reads the move's direction (r 0.32 with the signed return,
    0.14 on other days): a burst leaning up / down by >= 2 articles
    averages +1.66% / -2.02%.
  * several topics trend a day (on average 2.4, p90 6; 5.9 a day since
    2026-11) and 88% of bursts last one day.

An article counts for EVERY topic one of its keywords maps to, never
only for its own industry tag — 91% of the industry-keyword mentions
sit in articles tagged with another industry.

Orchestration: analysis_daily step, AFTER builds.text (the keyword
rows) and the news digestion. Reads text.news_keywords ⋈
static.keyword_maps ⋈ text.news ⋈ text.news_digestions ⟈
text.news_providers + stats.v_index_daily (the calendar). Underlying
returns are deliberately NOT stored — join stats.industry_basic_stats /
stats.v_index_daily on the date. --force truncates the three tables and
rebuilds them; the default run writes the trading days the ledger
lacks, the uncovered days whose articles have arrived, and recomputes
the 10-day tail.
"""
from _common.data_pipeline import bootstrap_runtime

# CPU-only pipeline: the frames are text-scale (keyword rows — no
# GPU-width compute), and the nightly chain runs alongside the resident
# local-model host whose VRAM bootstrap_runtime()'s GPU gate would
# contest (the text.news_text_daily precedent).
bootstrap_runtime(gpu_mode="off", require_gpu=False)

from _common.log_setup import setup_logging  # noqa: E402

setup_logging("news_topics")

from text.news_topics.pipeline import NewsTopicsAnalysis  # noqa: E402

if __name__ == "__main__":
    NewsTopicsAnalysis().execute()
