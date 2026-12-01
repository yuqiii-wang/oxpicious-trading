-- SQL write action — static.secret_config INSERT (UI: Config → Secrets tab, "New").
-- Executed by data_viz/api/services/secret-config.service.ts through the pg
-- primary pool with $n parameters; convention of this tree (the app/layer
-- prefix mirrors the executing code's dir under data_viz/):
--   database/sql_writes/<app>/<layer>/<table>/<action>.sql
--
-- Params (node-postgres $n, in order — THE SERVICE's array order:
-- secret_type, provider, sub_type, model_name, context_length,
-- input_modality, output_modality, api_url, api_key_enc, api_key_hint,
-- is_active, is_default, notes):
--   $1 secret_type     SMALLINT label code (static.label_dim 'secret_type': 0 llm | 1 web_search)
--   $2 provider        SMALLINT label code, domain SELECTED BY secret_type (the audit
--                      pattern): llm -> 'ext_llm_provider' (0 zhipu | 1 dummy | 2 local |
--                      3 tencent | 99 other); web_search -> 'ext_http_source'
--                      (15 zhipu | 13 zhihu | 99 other)
--   $3 sub_type        SMALLINT label code (static.label_dim 'secret_sub_type':
--                      0 general | 1 pro) — the credential service tier
--   $4 model_name      TEXT | NULL — llm: the model id (required); web_search: the engine or NULL
--   $5 context_length  INTEGER | NULL — llm only: max context window in tokens
--   $6 input_modality  SMALLINT label code (static.label_dim 'llm_modality':
--                      0 text | 1 text+vision | 2 text+image-gen | 3 audio | 99 other)
--   $7 output_modality SMALLINT — same 'llm_modality' domain (DEFAULT 0 = text)
--   $8 api_url         TEXT | NULL — the credential's endpoint
--   $9 api_key_enc     TEXT | NULL — ALREADY-ENCRYPTED key blob ('v1:…', AES-256-GCM by
--                      secret-box.service); plaintext NEVER reaches this file
--   $10 api_key_hint   TEXT | NULL — masked preview ('••••••••<last4>')
--   $11 is_active      BOOLEAN
--   $12 is_default     BOOLEAN — THE credential of its secret_type; the SERVICE
--                      demotes the previous holder first (demote_default.sql) —
--                      this insert only carries the flag
--   $13 notes          TEXT | NULL
--
-- (secret_type, provider, COALESCE(model_name,'')) is unique — a duplicate is
-- a UI error (the caller maps the empty RETURNING to 409), not a silent
-- overwrite. Returns the non-secret columns only.
INSERT INTO static.secret_config
    (secret_type, provider, sub_type, model_name, context_length,
     input_modality, output_modality, api_url,
     api_key_enc, api_key_hint, is_active, is_default, notes)
VALUES ($1::smallint, $2::smallint, $3::smallint, $4, $5::int,
        $6::smallint, $7::smallint, $8, $9, $10,
        $11::boolean, $12::boolean, $13)
ON CONFLICT (secret_type, provider, COALESCE(model_name, '')) DO NOTHING
RETURNING secret_id,
          secret_type,
          provider,
          sub_type,
          model_name,
          context_length,
          input_modality,
          output_modality,
          api_url,
          api_key_hint,
          is_active,
          is_default,
          notes,
          updated_at;
