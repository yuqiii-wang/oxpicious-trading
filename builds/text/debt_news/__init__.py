"""builds.text.debt_news — the debt big-move news + Q&A build (a DAILY
orchestration task). ``plan.py`` detects the big rises/drops across the
debt family's headline series; ``__main__`` builds the missing event
dates through the existing llm qa flow into ``llm.llm_qa`` (category
'debt')."""
