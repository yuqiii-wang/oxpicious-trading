-- ============================================================================
--  text.news_images — the news image stage's cross-run memory
--
--  One row per DISTINCT content image (sha256 of the BYTES — gov.cn serves
--  one poster under many URLs; 2026-12-14: 221 candidates collapsed to 169
--  distinct images across 17 rows sharing four posters), written by the
--  builds.text image → embedded-text enrichment stage once its read
--  SETTLES. The nightly stage used to re-gate every candidate and re-OCR
--  every text screenshot on every run (~7.5 min OCR-bound); a settled row
--  lets the next run skip the reads and rebuild the row's ````ocr fence
--  from the stored reading, so an article arriving LATER that shares an
--  already-read image still gets its block (with its own anchor URL —
--  blocks are per row, readings are per image).
--
--  Writer: builds.text.image_text.NewsImageStore (loaded once per stage,
--  flushed as ONE upsert at the stage's end). A FAILED read records
--  NOTHING (transient host outage / failed download / failed cloud chart
--  comprehension) — the next run retries it, the same contract as the
--  stage's in-run sha cache, which never caches failures either. The
--  image bytes themselves are never stored.
-- ============================================================================

CREATE TABLE IF NOT EXISTS text.news_images (
    sha256       TEXT        NOT NULL,     -- sha256 hex of the image bytes — the identity across URLs and runs
    is_ocr_done  SMALLINT    NOT NULL,     -- the settled outcome, news_image_state code (see COMMENT ON COLUMN)
    first_url    TEXT        NOT NULL,     -- the first URL the bytes were seen at (audit; the fence URL is per row, never this)
    verdict      JSONB,                    -- the jev gate's two noul reads {"text": p, "chart": p} (audit)
    reading      JSONB,                    -- state 1: the OcrReading payload (text/width/height/truncated/elements); state 2: the ChartComprehension payload; NULL for states 0/3
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT pk_news_images PRIMARY KEY (sha256)
);

COMMENT ON TABLE text.news_images IS
    'News content images by sha256 with their settled image-stage outcome '
    '(jev gate + OCR / chart comprehension) — the incremental memory that '
    'lets the nightly builds.text image stage skip already-read images. '
    'Written by builds.text.image_text.NewsImageStore; rows appear only '
    'when a read settles (failed reads stay absent and retry next run). '
    'Decode is_ocr_done via static.label_dim domain news_image_state.';

COMMENT ON COLUMN text.news_images.is_ocr_done IS
    'The stage outcome for these bytes (static.label_dim domain '
    'news_image_state): 0 gate_other = the jev gate read it as neither a '
    'text screenshot nor a stats chart (anchor stays untouched); '
    '1 text_ocr_done = text screenshot, OCR transcribed (reading carries '
    'the OcrReading payload a later row rebuilds its fence from); '
    '2 chart_done = stats chart, cloud comprehension read (reading carries '
    'the ChartComprehension payload); 3 ocr_unusable = text screenshot '
    'whose transcription failed the junk guard (anchor stays). Rows exist '
    'only in these settled states — a run that fails mid-read writes '
    'nothing, so the next run retries the image.';
