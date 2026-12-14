"""builds.text.macro_news — the macro big-move news + Q&A build (a DAILY
orchestration task). ``plan.py`` detects the big rises/drops across the
macro panel (global instruments, US indexes, the US treasury curve);
``__main__`` builds the missing event dates through the existing llm qa
flow into ``llm.llm_qa`` (category 'macro')."""
