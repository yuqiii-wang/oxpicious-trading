"""builds.text.industry_news — the industry big-fluctuation news + Q&A
build (a DAILY orchestration task). ``plan.py`` imports the canonical
is_big_fluctuation derivation (builds.text.big_market_mv) and skips
covered (industry, date) pairs; ``__main__`` builds the missing event
dates through the existing llm qa flow into ``llm.llm_qa`` (category
'industry_fluctuation')."""
