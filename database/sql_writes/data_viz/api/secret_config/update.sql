-- SQL write action — static.secret_config UPDATE (UI: Config → Secrets tab, row edit).
-- Executed by data_viz/api/services/secret-config.service.ts through the pg
-- primary pool with $n parameters; convention of this tree (the app/layer
-- prefix mirrors the executing code's dir under data_viz/):
--   database/sql_writes/<app>/<layer>/<table>/<action>.sql
--
-- Params (node-postgres $n, in order — THE SERVICE's array order:
-- secret_id, secret_type, provider, sub_type, model_name, context_length,
-- input_modality, output_modality, api_url, key_mode, api_key_enc,
-- api_key_hint, is_active, is_default, notes):
--   $1 secret_id       INTEGER — the row to update
--   $2 secret_type     SMALLINT label code (static.label_dim 'secret_type': 0 llm | 1 web_search)
--   $3 provider        SMALLINT label code, domain SELECTED BY secret_type (the audit
--                      pattern): llm -> 'ext_llm_provider' (0 zhipu | 1 dummy | 2 local |
--                      3 tencent | 99 other); web_search -> 'ext_http_source'
--                      (15 zhipu | 13 zhihu | 99 other)
--   $4 sub_type        SMALLINT label code (static.label_dim 'secret_sub_type':
--                      0 general | 1 pro) — the credential service tier
--   $5 model_name      TEXT | NULL — llm: the model id (required); web_search: the engine or NULL
--   $6 context_length  INTEGER | NULL — llm only: max context window in tokens
--   $7 input_modality  SMALLINT label code (static.label_dim 'llm_modality':
--                      0 text | 1 text+vision | 2 text+image-gen | 3 audio | 99 other)
--   $8 output_modality SMALLINT — same 'llm_modality' domain (DEFAULT 0 = text)
--   $9 api_url         TEXT | NULL — the credential's endpoint
--   $10 key_mode       INTEGER — the API key tri-state the UI form expresses:
--                        0 = KEEP   (no new key typed)   → api_key_enc/api_key_hint unchanged
--                        1 = REPLACE (new key typed)    → $11/$12 land (already encrypted/masked)
--                        2 = CLEAR  (explicit clear)    → api_key_enc/api_key_hint = NULL
--   $11 api_key_enc    TEXT | NULL — the REPLACEMENT blob (read only when key_mode = 1;
--                      plaintext NEVER reaches this file)
--   $12 api_key_hint   TEXT | NULL — the REPLACEMENT masked preview (read only when key_mode = 1)
--   $13 is_active      BOOLEAN
--   $14 is_default     BOOLEAN — THE credential of its secret_type; the SERVICE
--                      demotes the previous holder first (demote_default.sql,
--                      excluding THIS row) — this update only carries the flag
--   $15 notes          TEXT | NULL
--
-- No row matches an unknown/retired id → empty RETURNING (the caller maps
-- it to 404). Returns the non-secret columns only.
UPDATE static.secret_config
   SET secret_type    = $2::smallint,
       provider       = $3::smallint,
       sub_type       = $4::smallint,
       model_name     = $5,
       context_length = $6::int,
       input_modality  = $7::smallint,
       output_modality = $8::smallint,
       api_url        = $9,
       api_key_enc    = CASE WHEN $10::int = 1 THEN $11
                             WHEN $10::int = 2 THEN NULL
                             ELSE api_key_enc END,
       api_key_hint   = CASE WHEN $10::int = 1 THEN $12
                             WHEN $10::int = 2 THEN NULL
                             ELSE api_key_hint END,
       is_active      = $13::boolean,
       is_default     = $14::boolean,
       notes          = $15,
       updated_at     = now()
 WHERE secret_id = $1::int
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
