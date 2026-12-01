"""builds.text.ai_daily_qa — Persist the ai_daily Q&A into llm.llm_qa.

The DB half of the ai_daily flow since the ``--store`` removal from
``downloads.macro.ai_daily``: the downloader writes ARTIFACTS ONLY
(temps/ai_daily/*.json), and this step — run inside ``python -m
builds.text`` after the text.news upsert — stores each envelope's Q&A
into ``llm.llm_qa`` with its provenance:

  * text.news_groups + text.news_group_items — the ask's reference
    articles grouped as provenance (llm_agents.llm_qa.ensure_news_group);
  * llm.llm_qa — via llm_agents.llm_qa.upsert_qa (idempotent on
    (question, news_group_id); NULL-group rows matched explicitly), the
    formatted reference list as ``context``, category ``market_daily``
    and ``qa_date`` pinned to the ask's data date (target_date /
    movers plan_date, Asia/Shanghai midnight); the two daily
    geopolitics/economy asks (the embedded ``geo`` envelope — global
    news in English, China news in Chinese) store under the same
    category with the ask's own language on llm_qa.language;
  * llm.llm_qa_refs — one row per RESOLVED ARTICLE (PK (qa_id, news_id),
    representative ref tag, ref_type ``exact`` / resolved_via
    ``summary``), news_id resolved against the text.news rows the
    ai_daily LOADER wrote from the same hits (shared natural-key
    computation in builds.text.loaders.ai_daily.hit_news_row); hits with
    no loader row land anyway, each as its own text.news placeholder row
    built from the artifact's echo metadata, and ``is_used`` marks the
    references the answer actually cites (extract_cited_refs) — every
    reference loads, cited or not.

Deliberately NETWORK-FREE — unlike the llm_agents ``--store`` path there
is no per-ref corpus/ddgs re-resolution: the artifact's own hits are the
truth, exactly what the downloader received. Envelopes already stored
are skipped by (question, qa_date) so re-runs (and artifacts a --store
run stored before the removal) never duplicate llm_qa rows.

Movers asks of artifacts written BEFORE the movers references embedding
carry no hits — they store without provenance; those days were already
stored by --store runs, so in practice only skips hit that path.
"""
from __future__ import annotations

import datetime
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from _common.build_commons import bulk_upsert_async
from _common.sql_views import render_sql_view
from builds.text.loaders._parsing import parse_date_str
from builds.text.loaders.ai_daily import (
    iter_ai_daily_envelopes,
    resolve_hit_title,
)
from llm_agents.llm_qa import upsert_qa
from llm_agents.online_search_summary import DAILY_CATEGORY
from llm_agents.online_search_summary.core.citations import (
    extract_cited_refs, format_references, normalize_refer,
)
from llm_agents.online_search_summary.core.models import (
    SHANGHAI_TZ, SearchHit,
)
from llm_agents.online_search_summary.storage.matching import (
    REF_TYPE_EXACT, REF_WINDOW_DAYS, VIA_SUMMARY, date_from_url,
    hit_ref_time, in_ref_window,
)
from llm_agents.online_search_summary.storage.resolve import (
    ResolvedRef, build_ref_rows,
)

from builds.text.data_definitions import (
    _QaDoc,
    LANGUAGE,
)
from builds.text.upsert import title_hash_of
logger = logging.getLogger(__name__)

QA_TABLE = "llm.llm_qa"
REFS_TABLE = "llm.llm_qa_refs"


                                        # the global geo ask, else zh)


def _hit(d: Dict[str, Any]) -> Optional[SearchHit]:
    """Rebuild a SearchHit from an artifact reference dict.

    publish_date is derived from the raw string alone (the artifacts store
    publish_date: null for slash-form raws like 2026/09/14) so the text.news
    natural key and ref_time agree with what the loader wrote from the same
    hit.
    """
    if not isinstance(d, dict):
        return None
    # Same title resolution as the loader's hit_news_row — the ref-key
    # below must stay byte-identical to the text.news row key the
    # loader wrote (the shared cache makes the LLM headline agree).
    title = resolve_hit_title(d.get("title") or "")
    if not title:
        return None
    return SearchHit(
        refer=d.get("refer") or "",
        title=title,
        content=d.get("content"),
        link=d.get("link"),
        media=d.get("media"),
        icon=d.get("icon"),
        publish_date=parse_date_str(d.get("publish_date_raw")),
        publish_date_raw=d.get("publish_date_raw"),
    )


def _midnight(d: datetime.date) -> datetime.datetime:
    return datetime.datetime.combine(d, datetime.time.min, tzinfo=SHANGHAI_TZ)




def _build_docs() -> List[_QaDoc]:
    """One _QaDoc per general summary + per geopolitics ask + per movers
    ask across artifacts."""
    docs: List[_QaDoc] = []
    for _path, data, is_movers_file, file_date in iter_ai_daily_envelopes():
        if not is_movers_file:
            question = (data.get("question") or "").strip()
            answer = (data.get("answer") or "").strip()
            if question and answer:
                docs.append(_QaDoc(
                    question=question, answer=answer,
                    qa_date=_midnight(file_date), industry_id=None,
                    hits=[h for h in map(_hit, data.get("references") or [])
                          if h is not None],
                    llm_model=data.get("model")))

            # The daily geopolitics/economy asks (embedded by
            # downloads.macro.ai_daily under ``geo`` — global-English and
            # China-Chinese news + market implications; older artifacts
            # carry none). Broad-market asks: industry_id None -> the
            # broad-market tag at sync, like the general summary.
            geo_env = data.get("geo")
            if isinstance(geo_env, dict):
                for asked in geo_env.get("asks") or []:
                    if not isinstance(asked, dict):
                        continue
                    question = (asked.get("question") or "").strip()
                    answer = (asked.get("answer") or "").strip()
                    if not question or not answer:
                        continue
                    docs.append(_QaDoc(
                        question=question, answer=answer,
                        qa_date=_midnight(file_date), industry_id=None,
                        hits=[h for h in map(_hit,
                                             asked.get("references") or [])
                              if h is not None],
                        llm_model=asked.get("model"),
                        language=(asked.get("lang") or "").strip()
                        or LANGUAGE))

        env = data if is_movers_file else data.get("movers")
        if not isinstance(env, dict):
            continue
        plan_date = parse_date_str(env.get("plan_date")) or file_date
        for asked in env.get("asked") or []:
            if not isinstance(asked, dict):
                continue
            question = (asked.get("question") or "").strip()
            answer = (asked.get("answer") or "").strip()
            if not question or not answer:
                continue
            docs.append(_QaDoc(
                question=question, answer=answer,
                qa_date=_midnight(plan_date),
                industry_id=(asked.get("industry_id") or "").strip() or None,
                hits=[h for h in map(_hit, asked.get("references") or [])
                      if h is not None],
                llm_model=asked.get("model")))
    return docs


def hit_news_key(
    h: SearchHit,
    fallback_date: datetime.date,
) -> Tuple[str, str, datetime.date]:
    """The text.news natural key of a hit — byte-identical to the key of the
    row builds.text.loaders.ai_daily.hit_news_row wrote for it: (stripped
    title, media or 'web', raw-date or URL-date or the envelope's date)."""
    return ((h.title or "").strip(),
            (h.media or "").strip() or "web",
            h.publish_date or date_from_url(h.link) or fallback_date)


class AiDailyQaSync:
    """Conn-scoped ai_daily Q&A sync (one asyncpg connection).

    Code motion of the former module-level conn-first functions: the entry
    function ``sync_ai_daily_qa`` became :meth:`AiDailyQaSync.sync`, the
    private conn helpers became methods — names, SQL, sequencing, and log
    lines unchanged. The artifact-parsing helpers above (`_QaDoc`, ``_hit``,
    ``_midnight``, ``_build_docs``, ``hit_news_key``) are pure and stay
    module-level.
    """

    def __init__(self, conn) -> None:
        self.conn = conn

    async def _news_ids_by_key(
        self,
        keys: List[Tuple[str, str, datetime.date]],
    ) -> Dict[Tuple[str, str, datetime.date], int]:
        """Stored news_id per (title, source, date) natural key — PK-index
        probes on (title_hash, source, date). The hash of each key's title
        is passed (md5(title), the PK's title member since 2026-11-20): the
        raw title has no index, so the former title-keyed match read the
        whole table per document."""
        if not keys:
            return {}
        view = render_sql_view(
            "builds/text/ai_daily_qa/news/ids_by_natural_key",
            title_hashes=[title_hash_of(k[0]) for k in keys],
            sources=[k[1] for k in keys],
            dates=[k[2] for k in keys])
        rows = await self.conn.fetch(view.sql, *view.params)
        return {(r["title"], r["source"] or "", r["date"]): r["news_id"]
                for r in rows}

    async def _stored_qa_keys(self) -> set:
        """{(question, qa_day)} already in llm.llm_qa for this flow's category."""
        rows = await self.conn.fetch(
            f'SELECT question, '
            f'(qa_date AT TIME ZONE \'Asia/Shanghai\')::date AS qa_day '
            f'FROM {QA_TABLE} WHERE category = $1', DAILY_CATEGORY)
        return {(r["question"], r["qa_day"]) for r in rows}

    async def _resolve_hits(
        self,
        doc: _QaDoc,
        *,
        industry_id: Optional[str],
    ) -> Tuple[List[int], List[ResolvedRef]]:
        """Resolve the ask's hits to (group news_ids, ResolvedRefs).

        Every hit the ai_daily loader stored resolves (shared natural key).
        Misses are NOT dropped: each is stored as its own text.news row (the
        artifact's echo metadata, network-free — see _store_misses) so
        llm.llm_qa_refs keeps every reference. Group ids are news_id
        first-occurrence order, mirroring the --store path.
        """
        if not doc.hits:
            return [], []
        # Pre-embedding artifacts carry an empty refer, bare-index refers also
        # occur — canonicalize to ref_N so the stored tag stays addressable.
        for i, h in enumerate(doc.hits):
            h.refer = normalize_refer(h.refer, i)
        keys = [hit_news_key(h, doc.qa_date.date()) for h in doc.hits]
        id_by_key = await self._news_ids_by_key(keys)

        resolved: List[ResolvedRef] = []
        misses: List[SearchHit] = []
        for h, key in zip(doc.hits, keys):
            news_id = id_by_key.get(key)
            if news_id is None:
                misses.append(h)
            else:
                resolved.append(ResolvedRef(h.refer, REF_TYPE_EXACT, news_id,
                                            h.link, hit_ref_time(h),
                                            via=VIA_SUMMARY))
        if misses:
            resolved.extend(await self._store_misses(doc, misses,
                                                     industry_id=industry_id))
        # Refs whose KNOWN publish date sits outside the qa's interest window
        # ([qa day - 20d, qa day]) are dropped before the group provenance and
        # the refs rows — they predate what the question (dated by the
        # artifact's plan/target date) is about; unknown-dated refs stay.
        qa_day = doc.qa_date.date()
        kept = [r for r in resolved if in_ref_window(r.ref_time, qa_day)]
        n_dropped = len(resolved) - len(kept)
        if n_dropped:
            logger.info("    [DB] %d ref(s) outside the qa interest window "
                        "(qa_day=%s, -%dd) dropped", n_dropped, qa_day.isoformat(),
                        REF_WINDOW_DAYS)
        resolved = kept
        group_ids: List[int] = []
        seen: set = set()
        for r in resolved:
            if r.news_id not in seen:
                seen.add(r.news_id)
                group_ids.append(r.news_id)
        return group_ids, resolved

    async def _store_misses(
        self,
        doc: _QaDoc,
        misses: List[SearchHit],
        *,
        industry_id: Optional[str],
    ) -> List[ResolvedRef]:
        """Store each unmatched hit as its own text.news row; return its
        ResolvedRefs.

        A hit with no loader row is still a reference the answer was served,
        so llm.llm_qa_refs keeps it instead of dropping it. NETWORK-FREE:
        the row carries the artifact's own echo metadata (snippet content
        when present, like the loader's rows) and can be re-resolved in
        place by a later run.
        """
        fallback_date = doc.qa_date.date()
        from builds.text.keywords import get_taxonomy
        taxonomy = get_taxonomy()
        seen: set = set()
        news_rows: List[Dict[str, Any]] = []
        for h in misses:
            source = (h.media or "").strip() or "web"
            date = h.publish_date or date_from_url(h.link) or fallback_date
            key = (h.title, source, date)
            if key in seen:          # one row per article, several tags may hit it
                continue
            seen.add(key)
            text = h.title + "\n" + (h.content or "")
            ind = industry_id
            if ind is None:
                _, ind = taxonomy.match(text)
            news_rows.append({
                "title": h.title, "content": h.content, "date": date,
                "source": source, "url": h.link, "author": None,
                "industry_id": ind, "sector_id": taxonomy.sector_of(ind),
                "word_count": taxonomy.word_count(text) if h.content else None,
                "votes": None,
            })
        if not news_rows:
            return []
        # Same writer shape as the main news upsert: build_news_rows adds
        # title_hash (md5(title)), the PK's title member since the raw-title
        # PK broke at the btree index-entry cap (2026-11-20) — the conflict
        # key and the search_tsv PK columns both ride on it.
        from builds.text.upsert import build_news_rows
        write_rows = build_news_rows(news_rows)
        await bulk_upsert_async(self.conn, "text.news", write_rows,
                                ["title_hash", "source", "date"])
        # search_tsv (TSV_SPECS): index the just-written refs.
        from _common.tokenization import SearchIndexer
        await SearchIndexer.get().set_search_tsv_async(
            self.conn, "text.news", write_rows, only_missing=True)
        id_by_key = await self._news_ids_by_key(
            [(r["title"], r["source"], r["date"]) for r in news_rows])
        out: List[ResolvedRef] = []
        for h in misses:
            key = (h.title, (h.media or "").strip() or "web",
                   h.publish_date or date_from_url(h.link) or fallback_date)
            news_id = id_by_key.get(key)
            if news_id is None:
                logger.error("    [DB] %s: placeholder news row re-find failed "
                             "for %r", __name__, h.title[:60])
                continue
            out.append(ResolvedRef(h.refer, REF_TYPE_EXACT, news_id, h.link,
                                   hit_ref_time(h), via=VIA_SUMMARY))
        return out

    async def sync(self) -> Tuple[int, int]:
        """Store every not-yet-stored ai_daily Q&A; return (stored, skipped).

        Idempotent: a (question, qa_date) already in llm.llm_qa (category
        market_daily — including rows the removed --store path wrote) is
        skipped, so the build can re-run freely over growing artifact
        history.
        """
        docs = _build_docs()
        if not docs:
            return 0, 0
        stored = await self._stored_qa_keys()
        # Broad-market tag for the general summary (the removed --store flow
        # pinned the same tag; movers asks carry their own industry_id).
        from downloads.macro.ai_daily import movers
        broad = await movers.broad_industry_id(self.conn)
        from builds.text.keywords import get_taxonomy
        taxonomy = get_taxonomy()

        n_stored = n_skipped = 0
        for doc in docs:
            key = (doc.question, doc.qa_date.date())
            if key in stored:
                n_skipped += 1
                continue
            industry_id = doc.industry_id if doc.industry_id is not None else broad
            group_ids, resolved = await self._resolve_hits(
                doc, industry_id=industry_id)
            # is_used per ref: the answer's own citation tags (the LLM-answer
            # half of the search/summary separation — refs load regardless).
            cited = set(extract_cited_refs(doc.answer))
            qa_id = await upsert_qa(
                self.conn, doc.question, doc.answer,
                context=format_references(doc.hits) or None,
                category=DAILY_CATEGORY, industry_id=industry_id,
                sector_id=taxonomy.sector_of(industry_id),
                news_ids=group_ids or None, llm_model=doc.llm_model,
                language=doc.language, qa_date=doc.qa_date)
            n_refs = 0
            if resolved:
                # PK (qa_id, news_id): re-sync refreshes the resolution AND
                # the is_used typing in place.
                ref_rows = build_ref_rows(qa_id, resolved, cited=cited)
                n_refs = len(ref_rows)
                await bulk_upsert_async(self.conn, REFS_TABLE, ref_rows,
                                        ["qa_id", "news_id"])
            # has_refs mirrors the table state (see the store's write path).
            has_refs = await self.conn.fetchval(
                f'SELECT EXISTS (SELECT 1 FROM {REFS_TABLE} WHERE qa_id = $1)',
                qa_id)
            await self.conn.execute(
                f'UPDATE {QA_TABLE} SET has_refs = $2 WHERE qa_id = $1',
                qa_id, has_refs)
            stored.add(key)
            n_stored += 1
            logger.info("    [DB] ai_daily Q&A stored qa_id=%s (%s) refs=%d",
                        qa_id, doc.question[:40], n_refs)
        return n_stored, n_skipped
