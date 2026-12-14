-- ----------------------------------------------------------------------------
--  Secrets config — static.secret_config, the UI-editable registry of
--  EXTERNAL CREDENTIALS (the Config page's Secrets tab; DDL home
--  database/sql/static/secrets/, writes via the SQL action files under
--  database/sql_writes/data_viz/api/secret_config/). Renamed from
--  static.llm_config 2026-11-06 when web-search credentials joined —
--  the rename DROPs the old table here (it held only the keyless seed
--  row at rename time; the project-root .env keys migrated in
--  separately by temp_scripts/migrate_env_secrets.mjs).
--
--  One row per (secret_type, provider, model_name): the endpoint +
--  context window + API key a consumer resolves AT STARTUP — the deep
--  agent its chat config at agent start
--  (llm_agents/deep_agents/llm_config.py), every BaseLlmProvider its
--  key as the env chain's successor (llm_agents/_core/secret_config.py
--  — the root .env was deleted after the migration). is_default marks
--  THE row of a secret_type the general lanes resolve when nothing is
--  explicitly passed — the chat model is no longer hardcoded anywhere
--  (the providers read the registry instead); 2026-11-27.
--
--  secret_type is a static.label_dim SMALLINT code ('secret_type');
--  provider is the AUDIT'S SELECTED-DOMAIN pattern
--  (monitor.external_resource_audit): decoded via 'ext_llm_provider'
--  when secret_type = llm / jev / tokenization / ocr / pdf_parse, via
--  'ext_http_source' when web_search.
--
--  sub_type is the credential's SERVICE TIER, a static.label_dim
--  SMALLINT code ('secret_sub_type'): 0 general — the standard tier
--  (glm flash chat models, the offline dummy, generic content
--  search) — or 1 pro — the paid-pro tier (the zhipu search_pro
--  web-search engine). ONE shared domain across both types: it
--  classifies the tier, not the provider, so no selected-domain
--  split here (DEFAULT 0 — an unspecified tier is general).
--
--  The API key is the ONE secret this table stores: it lands ONLY as
--  AES-256-GCM ciphertext (api_key_enc, key = LLM_SECRET_KEY in
--  database/.env) plus a masked preview (api_key_hint, last 4 chars).
--  NO API column ever selects api_key_enc — the plaintext exists
--  exclusively in-process: the Node side encrypts on save, the Python
--  side decrypts at consumer start. DB dumps / replica WAL therefore
--  carry ciphertext only.
-- ----------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS static;

-- the llm_config era's table — renamed away (empty of user data at the
-- rename; keys arrive via the migration, not this DDL)
DROP TABLE IF EXISTS static.llm_config CASCADE;
DROP TABLE IF EXISTS static.secret_config CASCADE;

CREATE TABLE static.secret_config (
    secret_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    secret_type    SMALLINT NOT NULL,  -- label code (static.label_dim 'secret_type'): 0=llm, 1=web_search, 2=jev, 3=tokenization, 4=ocr, 5=pdf_parse
    provider       SMALLINT NOT NULL,  -- selected domain (see COMMENT): ext_llm_provider when llm/jev/tokenization/ocr/pdf_parse; ext_http_source when web_search
    sub_type       SMALLINT NOT NULL DEFAULT 0,  -- label code (static.label_dim 'secret_sub_type'): 0=general, 1=pro — the service tier
    model_name     TEXT,               -- llm: the model id (REQUIRED on llm rows); jev/tokenization/ocr/pdf_parse: the host's model id; web_search: the engine (e.g. search_pro) or NULL
    context_length INTEGER,            -- chat (llm) rows only: max CONTEXT window in tokens; NULL = unspecified
    input_modality  SMALLINT NOT NULL DEFAULT 0,  -- label code (static.label_dim 'llm_modality'): the modality profile the model ACCEPTS — 0=text, 1=text+vision, 2=text+image-gen, 3=audio, 4=image (ocr / pdf_parse), 99=other
    output_modality SMALLINT NOT NULL DEFAULT 0,  -- label code (static.label_dim 'llm_modality'): the modality profile the model PRODUCES — same domain, DEFAULT 0 = text
    api_url        TEXT,               -- the credential's endpoint; NULL = the consumer's built-in default
    api_key_enc    TEXT,               -- 'v1:<b64(iv 12B)>.<b64(ct||tag)>' AES-256-GCM; NEVER selected by the API
    api_key_hint   TEXT,               -- masked preview '••••••••<last 4>' — all the API ever surfaces
    is_active      BOOLEAN NOT NULL DEFAULT TRUE,  -- FALSE retires the row without deleting it
    is_default     BOOLEAN NOT NULL DEFAULT FALSE,  -- THE default credential of its secret_type — general lanes resolve here first
    notes          TEXT,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- llm rows name their model (the chat payload needs it); web
    -- search rows may leave it NULL
    CONSTRAINT ck_secret_config_llm_model
        CHECK (secret_type <> 0 OR model_name IS NOT NULL)
);

-- ONE default per credential family: the general lanes pick the
-- is_default row FIRST (the deep agent's chat config orders
-- is_default DESC before updated_at), so at most one row per
-- secret_type may carry the flag. The UI write path demotes the
-- previous holder before promoting a new one; this index is the
-- integrity backstop.
CREATE UNIQUE INDEX uq_secret_config_default
    ON static.secret_config (secret_type)
    WHERE is_default;

-- (secret_type, provider, model) identity — model_name is nullable (a
-- zhihu search credential names no engine), so the uniqueness rides a
-- COALESCE expression index: a table-level UNIQUE cannot carry
-- expressions.
CREATE UNIQUE INDEX uq_secret_config_identity
    ON static.secret_config (secret_type, provider, COALESCE(model_name, ''));

COMMENT ON TABLE  static.secret_config IS 'External credential registry — one row per (secret_type, provider, model): endpoint + context length + API key (encrypted at rest). UI-editable (Config → Secrets tab) via database/sql_writes/data_viz/api/secret_config/; consumed at STARTUP (deep agent per run: llm_agents/deep_agents/llm_config.py; every provider''s key fallback: llm_agents/_core/secret_config.py — successor of the deleted root .env keys).';
COMMENT ON COLUMN static.secret_config.secret_id IS 'Surrogate identity — the UI update targets this id; (secret_type, provider, model_name) is the natural uniqueness (COALESCE index: web_search rows may name no model).';
COMMENT ON COLUMN static.secret_config.secret_type IS 'The credential family, as its static.label_dim (''secret_type'') SMALLINT code: 0 llm | 1 web_search | 2 jev (the local-model host''s Jev / System One decision model, /v1/systemone) | 3 tokenization (its StructBERT word segmenter, /v1/tokenization/segment) | 4 ocr (its PaddleOCR-VL image transcriber, /v1/ocr) | 5 pdf_parse (its PDF-Extract-Kit parsing model, /v1/pdf/parse — page images in, layout blocks / table text out). Selects the provider domain (audit pattern).';
COMMENT ON COLUMN static.secret_config.provider IS 'The credential''s provider — domain SELECTED BY secret_type (monitor.external_resource_audit pattern): ''ext_llm_provider'' when llm / jev / tokenization / ocr / pdf_parse (0 zhipu | 1 dummy | 2 local | 99 other), ''ext_http_source'' when web_search (15 zhipu | 13 zhihu | 99 other).';
COMMENT ON COLUMN static.secret_config.sub_type IS 'The credential''s SERVICE TIER — static.label_dim (''secret_sub_type'') SMALLINT code: 0 general (glm flash chat models, the offline dummy, generic content search) | 1 pro (the zhipu search_pro web-search engine). ONE shared domain across both secret_types (classifies the tier, not the provider); DEFAULT 0 — an unspecified tier is general.';
COMMENT ON COLUMN static.secret_config.model_name IS 'llm rows: the chat-completion model id, e.g. glm-5.3-flash (required — ck_secret_config_llm_model). jev / tokenization / ocr / pdf_parse rows: the host''s registered model id, e.g. onejev-1.6-4b / word-segmenter-zh / paddleocr-vl-1.6 / pdf-extract-kit-1.0. web_search rows: the search engine, e.g. search_pro, or NULL (zhihu names none). TEXT by contract (open-ended vocabulary).';
COMMENT ON COLUMN static.secret_config.context_length IS 'Chat (llm) rows only: the model''s max CONTEXT window in tokens (input + output); NULL = unspecified. Informational today — consumers enforce their own per-request output ceilings (deep_agent_config.json max_output_tokens).';
COMMENT ON COLUMN static.secret_config.input_modality IS 'The MODALITY PROFILE the credential''s model ACCEPTS — static.label_dim (''llm_modality'') SMALLINT code, ONE shared domain across both modality columns (the secret_sub_type pattern): 0 text | 1 text+vision (also accepts images — the VLM case, e.g. glm-5.3-flash) | 2 text+image-gen | 3 audio | 4 image (IMAGES ONLY in, no text part — the OCR lane paddleocr-vl-1.6 and the PDF-parse lane pdf-extract-kit-1.0) | 99 other. DEFAULT 0 — an unspecified modality is plain text. Consumers consult it before sending images (the news image lane''s chart comprehension: builds/text/image_text.py via llm_agents/deep_agents/llm_config.py).';
COMMENT ON COLUMN static.secret_config.output_modality IS 'The MODALITY PROFILE the credential''s model PRODUCES — static.label_dim (''llm_modality'') SMALLINT code, same domain as input_modality: 0 text | 1 text+vision | 2 text+image-gen (image output) | 3 audio | 99 other. DEFAULT 0 = text.';
COMMENT ON COLUMN static.secret_config.api_url IS 'The credential''s endpoint URL (chat completions / web search); NULL = the consumer class keeps its built-in default. TEXT by contract (URLs are open-ended).';
COMMENT ON COLUMN static.secret_config.api_key_enc IS 'The API key, AES-256-GCM ENCRYPTED: ''v1:<base64 iv>.<base64 ciphertext||tag>'', key = the 32-byte LLM_SECRET_KEY from database/.env (Node crypto + Python cryptography.hazmat AESGCM share the format). Plaintext is never stored, never selected, never logged.';
COMMENT ON COLUMN static.secret_config.api_key_hint IS 'Masked preview of the stored key, ''••••••••'' + the last 4 characters — the ONLY key-shaped value any API/UI read returns. Recomputed server-side on every key set/replace.';
COMMENT ON COLUMN static.secret_config.is_active IS 'FALSE retires a row without deleting it — the startup loaders only consider is_active rows (no DELETE action exists).';
COMMENT ON COLUMN static.secret_config.is_default IS 'THE default credential of its secret_type — the general lanes resolve HERE first when no model/credential is explicitly passed (the deep agent''s chat config orders is_default DESC before updated_at; the chat providers resolve their model from the newest active row of their own provider label the same way). ONE default per secret_type (uq_secret_config_default, partial unique); the UI write path demotes the previous holder before promoting a new one.';
COMMENT ON COLUMN static.secret_config.updated_at IS 'Write stamp — set by the sql_writes INSERT/UPDATE actions and the seed''s DEFAULT.';
