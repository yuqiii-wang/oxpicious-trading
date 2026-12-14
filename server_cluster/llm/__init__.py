"""server_cluster.llm — the resident local-model host.

The server cluster's FIFTH area server (the ``llm`` area; migrated from
``llm_agents.local_model_host`` 2026-11) and unlike the four jobs areas
it serves its OWN model-host app (``create_app``), not the shared jobs
surface of ``_common.app_factory``. one always-on FastAPI process
(127.0.0.1:8767, beside the MCP daemon 8765 / deep-agent daemon 8766 /
former dummy-llm server 8768) that owns every LOCAL AI model of this
repo — four backend kinds:

  * ``dummy-1`` (kind ``dummy``) — the offline chat-completions
    simulation (``test.dummy_llm.DummyLlmProvider`` gherkin feature
    replies + rate-limit error injection; migrated from the former
    standalone ``test.dummy_llm.server``),
  * ``word-segmenter-zh`` (kind ``tokenization``) — the StructBERT
    Chinese word segmenter (``_common.tokenization``), the tokenization
    LLM served as request/response,
  * ``onejev-1.6-4b`` (kind ``jev``) — the OmniJev OneJev1.6-4B Jev
    decision model (a "System One" model: typed questions → calibrated
    probabilities, fine-tuned from Qwen3.5-4B) via transformers,
  * ``paddleocr-vl-1.6`` (kind ``ocr``) — the PaddleOCR-VL-1.6 OCR /
    vision-language transcription model (image files → the extracted
    text, the ``OCR:`` element prompts) via transformers,
  * ``pdf-extract-kit-1.0`` (kind ``pdf_parse``) — OpenDataLab's
    PDF-Extract-Kit 1.0: the PP-DocLayoutV2 layout detector (page
    images → layout blocks + reading order) and the StructEqTable
    table recognizer (table crops → markdown / html / latex), behind
    the two tasks of ``POST /v1/pdf/parse``.

Request surface — the standard OpenAI chat-completions API, the
standard Jev decision API, the OCR transcription API, the PDF-parse
API, and the host's own management endpoints:

  POST /v1/chat/completions            (+ ZhiPu mirror /api/paas/v4/...)
  POST /v1/systemone                   (Jev: noul / choice / score →
                                        calibrated answers)
  POST /v1/ocr                         (OCR: image files → the
                                        extracted text)
  POST /v1/pdf/parse                   (PDF: page images → layout
                                        blocks; table crops → table
                                        text)
  GET  /v1/models  |  GET /v1/models/{id}
  POST /v1/models/{id}/load | /offload-to-disk
                                        (admin: lifecycle API — offload
                                        is always TO DISK: out of VRAM
                                        and RAM, a cold load next use)
  POST /v1/models/offload-all-to-disk   (admin: manual save-memory —
                                        every loaded model in one call)
  POST /v1/tokenization/segment        (word segmentation batches)
  GET  /health | /stats  |  POST /control (dummy rate-limit knobs)

Model management lives in :mod:`.manager`: one registry, per-model
lifecycle actions serialized on a lock, ONE idle-policy watchdog driving
ONE policy (default 600 s idle → the weights are offloaded to disk,
neither RAM nor VRAM keeping them; the next request cold-loads) and a
warm-up pass at startup. There is no RAM tier (removed 2026-11-27). The
jev and ocr backends load STRAIGHT onto the GPU with ``device_map``
(``backends.direct_loader`` pages the file in first; the disk → CPU RAM
→ GPU route stays as the fallback). The weights live under this
package's gitignored ``local_models/`` subdir.

Request scheduling lives in :mod:`.batching` — an isolated package (no
FastAPI, no backends; only ``batching/adapters.py`` touches a backend):
the segment / systemone / ocr routes submit their work to a per-model
queue whose worker forms each batch UNDER the model lock. Waiting items
are REARRANGED into length-similar batches (shortest bucket first), and
an item that has already waited ``max_queue_wait_s`` goes next even
alone; items of one batch complete independently. The OCR lane runs
CONTINUOUSLY: finished images are evicted from the running decode at
once and newly queued ones join between decode steps, until the
admission window closes. Knobs: ``batching`` in ``host_config.json``
(chat streaming and pdf_parse stay direct).

Layout (the official FastAPI structure, right-sized): ``app.py`` is the
composition root (``create_app``); ``routers/`` splits the HTTP layer by
resource (chat / jev / ocr / models_admin / tokenization / ops, thin —
wire concerns only) over the service layer ``manager.py`` +
``backends/`` + ``batching/``; the typed payloads live in
``data_definitions/``;
in-repo HTTP clients use ``client.py``. In-repo consumers of the
segmenter are host-first
automatically (``_common.tokenization.chinese_word_segmenter`` —
in-process torch fallback keeps pipelines alive when the host is down);
``SearchIndexer`` callers need no change at all.

Run: ``python -m server_cluster.llm`` (--host --port --config
--idle-offload-s --no-warmup). ALWAYS-ON: registered in
``_common/service_heartbeat.py`` ``MONITORED_SERVICES`` — the stream
watchdog starts/restarts it like the other daemons; ``main()``
registers the heartbeat (the app-factory form stays heartbeat-free).
"""
from __future__ import annotations

# The OpenAI-style base path and the default port — mirrored by
# .client.LocalModelHostClient and the seeded dummy secret_config row.
API_PREFIX = "/v1"
DEFAULT_PORT = 8767

# The cluster area key — also this package's name within server_cluster
# (mirrors the four jobs areas' __init__ shape).
AREA = "llm"

# The heartbeat/service name — the module path itself (the watchdog's
# spawn contract; MONITORED_SERVICES lists this exact string).
SERVICE = "server_cluster.llm"


def create_app(config=None, manager=None):
    """The app-factory form (uvicorn programmatic runs, TestClient) —
    imports :mod:`.app` lazily so ``import server_cluster.llm``
    (e.g. for SERVICE/client constants) stays fastapi-free. See
    ``app.create_app`` for the parameters; the class-first shell
    (config + manager + app) is ``server.LocalModelHost``."""
    from .app import create_app as _create_app

    return _create_app(config=config, manager=manager)


__all__ = ["AREA", "API_PREFIX", "DEFAULT_PORT", "SERVICE", "create_app"]
