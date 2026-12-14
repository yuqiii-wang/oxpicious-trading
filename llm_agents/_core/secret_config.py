"""llm_agents._core.secret_config — the DB secret registry's Python reader.

``static.secret_config`` (DDL database/sql/static/secrets/, Config →
Secrets tab) is the successor of the project-root ``.env`` keys: the
.env was migrated INTO this table (AES-256-GCM ``api_key_enc``) and
deleted 2026-11-06. Every ``BaseLlmProvider`` resolves its key through
``get_secret`` (``base.py::_resolve_api_key`` — after the env chain,
which stays first for externally-set environments), keyed by the
provider's ``name`` + its ``SECRET_TYPE`` class var (the audit's
selected-domain contract: llm / jev / tokenization / ocr / pdf_parse
rows decode provider via 'ext_llm_provider', web_search rows via
'ext_http_source').

Caching: a small TTL (default 30s) per (secret_type, provider) — the
registry is STARTUP config (a provider resolves its key once at
construction), so the cache only collapses bursts of constructions,
never pins a stale key for long. Fail-soft: any problem — table
missing, DB down, undecryptable blob — logs a warning and returns
None (the caller raises its own no-key error).

Two reads per (secret_type, provider): the KEY (``get_secret`` —
every BaseLlmProvider's key fallback) and the MODEL
(``get_default_model`` — the chat providers' no-model default since
2026-11-27: the registry, not a class constant, names the model; an
explicitly passed model still wins). A third, ``get_serving_endpoint``
(2026-12-02), hands the local-model host lanes that address a specific
surface (ocr, pdf_parse) one row's api_url + model_name + api_key
TOGETHER.

Ciphertext format (shared with data_viz/api/services/secret-box.service,
which encrypts on UI save): ``v1:<b64 iv>.<b64 ciphertext||tag>``,
AES-256-GCM under the 32-byte ``LLM_SECRET_KEY`` from database/.env.
Plaintext exists only inside the returned value; never logged.

stdlib-only module: the DB and crypto imports are lazy inside the
functions, same as every other llm_agents DB consumer.
"""
from __future__ import annotations

import base64
import logging
import os
import time
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

logger = logging.getLogger(__name__)

_AUTH_TAG_BYTES = 16
_SECRET_ENV_VAR = "LLM_SECRET_KEY"
DEFAULT_TTL_SEC = 30.0


class SecretDecryptError(ValueError):
    """A stored API-key blob could not be decrypted (unrecognized
    format, or the LLM_SECRET_KEY master key is absent/wrong)."""


class ServingEndpoint(BaseModel):
    """One serving row's resolved endpoint triple (see
    :meth:`SecretRegistry.get_serving_endpoint`): the surface URL, the
    host's registered model id (``None`` where the row names none) and
    the DECRYPTED Bearer key (``None`` where the row carries none — the
    loopback host accepts any non-empty Bearer while its auth_token is
    null, so callers fall back to their documented dummy)."""

    api_url: Optional[str]
    model_name: Optional[str]
    api_key: Optional[str]


def _master_key() -> Optional[bytes]:
    """The 32-byte AES key from LLM_SECRET_KEY — explicit env wins,
    then database/.env (the file the DB connections already read; parsed
    directly so resolution has no import-order coupling). None (with a
    warning) when unset or not 64 hex chars."""
    hex_val = os.environ.get(_SECRET_ENV_VAR, "").strip()
    if not hex_val:
        env_path = Path(__file__).resolve().parents[2] / "database" / ".env"
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                name, _, value = line.partition("=")
                if name.strip() == _SECRET_ENV_VAR:
                    hex_val = value.strip()
                    break
        except OSError:
            return None
    if len(hex_val) == 64:
        try:
            return bytes.fromhex(hex_val)
        except ValueError:
            pass
    logger.warning(
        "LLM_SECRET_KEY missing or not 64 hex chars (env / database/.env) "
        "— stored secret_config API keys cannot be decrypted")
    return None


def decrypt_secret_blob(blob: str) -> str:
    """Decrypt one ``v1:<b64 iv>.<b64 ct||tag>`` api_key_enc blob
    (the exact bytes data_viz's secret-box.service produced). Raises
    SecretDecryptError on an unrecognized format, a missing master key,
    or an auth-tag mismatch — a wrong key can never yield bytes."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = _master_key()
    if key is None:
        raise SecretDecryptError(
            f"{_SECRET_ENV_VAR} not configured — cannot decrypt the stored API key")
    version, _, payload = blob.strip().partition(":")
    if version != "v1" or not payload:
        raise SecretDecryptError("unrecognized secret blob format")
    iv_b64, _, data_b64 = payload.partition(".")
    if not iv_b64 or not data_b64:
        raise SecretDecryptError("unrecognized secret blob format")
    iv = base64.b64decode(iv_b64)
    data = base64.b64decode(data_b64)
    if len(data) <= _AUTH_TAG_BYTES:
        raise SecretDecryptError("secret blob too short")
    try:
        plain = AESGCM(key).decrypt(iv, data, None)
    except Exception as exc:  # cryptography InvalidTag — never leak bytes
        raise SecretDecryptError(f"API key decrypt failed: {type(exc).__name__}") from exc
    return plain.decode("utf-8")


_SELECT_SQL = """
SELECT c.api_key_enc
  FROM static.secret_config c
  JOIN static.label_dim st ON st.domain = 'secret_type' AND st.code = c.secret_type
  JOIN static.label_dim ld ON ld.domain = (
          CASE WHEN st.label IN ('llm', 'jev', 'tokenization', 'ocr',
                                 'pdf_parse')
               THEN 'ext_llm_provider'
               ELSE 'ext_http_source' END)
       AND ld.code = c.provider
 WHERE c.is_active
   AND st.label = %s
   AND ld.label = %s
 ORDER BY c.updated_at DESC
 LIMIT 1
"""

# The default MODEL a chat provider resolves when no model is passed:
# the newest active secret row OF ITS OWN provider label — the row's
# model_name is the provider's model (is_default first on a tie: the
# family's THE-default row outranks a newer plain row of the same
# provider). The chat model is not hardcoded anywhere since
# 2026-11-27; every provider resolves it here (an explicit ctor/call
# model still wins upstream).
_DEFAULT_MODEL_SELECT_SQL = """
SELECT c.model_name
  FROM static.secret_config c
  JOIN static.label_dim st ON st.domain = 'secret_type' AND st.code = c.secret_type
  JOIN static.label_dim ld ON ld.domain = 'ext_llm_provider'
       AND ld.code = c.provider
 WHERE c.is_active
   AND st.label = %s
   AND ld.label = %s
   AND c.model_name IS NOT NULL
 ORDER BY c.is_default DESC, c.updated_at DESC
 LIMIT 1
"""

# One serving row's ENDPOINT + MODEL + KEY together — the local-model
# host lanes that address a specific surface (ocr: /v1/ocr; pdf_parse:
# /v1/pdf/parse) resolve their URL, the host's registered model id and
# the Bearer from ONE row. The family's is_default row outranks a newer
# plain row of the same provider (the default-model ordering).
_ENDPOINT_SELECT_SQL = """
SELECT c.api_url, c.model_name, c.api_key_enc
  FROM static.secret_config c
  JOIN static.label_dim st ON st.domain = 'secret_type' AND st.code = c.secret_type
  JOIN static.label_dim ld ON ld.domain = 'ext_llm_provider'
       AND ld.code = c.provider
 WHERE c.is_active
   AND st.label = %s
   AND ld.label = %s
 ORDER BY c.is_default DESC, c.updated_at DESC
 LIMIT 1
"""

class SecretRegistry:
    """The credential registry reader (2026-11-07 — the former module
    ``_CACHE`` global): one TTL cache per process, keyed
    (secret_type_label, provider_label, kind) with kind 'key' |
    'model'. Sync (provider construction is sync context), fail-soft
    (returns None with a warning), TTL-cached per pair so construction
    bursts cost one DB read per ttl window; a decryption miss is cached
    too, so a broken key doesn't re-query per construction."""

    def __init__(self) -> None:
        # (secret_type_label, provider_label, kind) -> (monotonic
        # expiry, the key / model str or the ServingEndpoint, or None)
        self._cache: dict[tuple[str, str, str], tuple[float, object]] = {}

    def get(self, provider_label: str, secret_type_label: str,
            *, ttl_sec: float = DEFAULT_TTL_SEC) -> Optional[str]:
        """The active credential's DECRYPTED key for one
        (secret_type, provider) — the newest updated_at row wins — or
        None."""
        return self._cached_read("key", provider_label, secret_type_label,
                                 self._load_key, ttl_sec)

    def get_default_model(self, provider_label: str,
                          secret_type_label: str = "llm",
                          *, ttl_sec: float = DEFAULT_TTL_SEC
                          ) -> Optional[str]:
        """The active credential's MODEL for one (secret_type,
        provider) — the newest updated_at row wins (the family's
        is_default row outranks it on the same provider) — or None.
        The chat providers' no-model default (the hardcoded
        DEFAULT_MODEL constants' successor)."""
        return self._cached_read("model", provider_label, secret_type_label,
                                 self._load_model, ttl_sec)

    def _cached_read(self, kind: str, provider_label: str,
                     secret_type_label: str, loader, ttl_sec: float
                     ) -> Optional[str]:
        cache_key = (secret_type_label, provider_label, kind)
        now = time.monotonic()
        cached = self._cache.get(cache_key)
        if cached is not None and cached[0] > now:
            return cached[1]
        value = loader(provider_label, secret_type_label)
        self._cache[cache_key] = (now + ttl_sec, value)
        return value

    def _load_key(self, provider_label: str,
                  secret_type_label: str) -> Optional[str]:
        row = self._fetch_row(_SELECT_SQL, provider_label,
                              secret_type_label, "api_key")
        if row is None or not row[0]:
            return None
        try:
            return decrypt_secret_blob(row[0])
        except SecretDecryptError as exc:
            logger.warning("secret_config api_key undecryptable for "
                           "%s/%s: %s", secret_type_label, provider_label,
                           exc)
            return None

    def _load_model(self, provider_label: str,
                    secret_type_label: str) -> Optional[str]:
        return self._fetch_row(_DEFAULT_MODEL_SELECT_SQL, provider_label,
                               secret_type_label, "model_name")[0]

    def get_serving_endpoint(
            self, provider_label: str, secret_type_label: str, *,
            ttl_sec: float = DEFAULT_TTL_SEC) -> Optional["ServingEndpoint"]:
        """The active serving row of one (secret_type, provider) — its
        ``api_url`` + ``model_name`` + decrypted ``api_key`` together
        (the family's is_default row first, the newest row on a tie), or
        None — the SAME TTL cache as the key / model reads (kind
        ``endpoint``). The local-model host lanes that address a
        specific surface (``ocr`` → /v1/ocr, ``pdf_parse`` →
        /v1/pdf/parse) resolve their endpoint, the host's registered
        model id and the Bearer from ONE row here."""
        return self._cached_read("endpoint", provider_label,
                                 secret_type_label,
                                 self._load_endpoint, ttl_sec)

    def _load_endpoint(self, provider_label: str,
                       secret_type_label: str) -> Optional["ServingEndpoint"]:
        api_url, model_name, key_enc = self._fetch_row(
            _ENDPOINT_SELECT_SQL, provider_label, secret_type_label,
            "endpoint")
        if api_url is None and model_name is None and key_enc is None:
            return None
        api_key: Optional[str] = None
        if key_enc:
            try:
                api_key = decrypt_secret_blob(key_enc)
            except SecretDecryptError as exc:
                logger.warning("secret_config api_key undecryptable for "
                               "%s/%s: %s", secret_type_label,
                               provider_label, exc)
        return ServingEndpoint(api_url=api_url, model_name=model_name,
                               api_key=api_key)

    def _fetch_row(self, sql: str, provider_label: str,
                   secret_type_label: str, what: str) -> tuple:
        try:
            from _common.db_commons import get_db_connection

            conn = get_db_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, (secret_type_label, provider_label))
                    row = cur.fetchone()
            finally:
                conn.close()
        except Exception as exc:  # noqa: BLE001 — fail-soft by contract
            logger.warning("secret_config %s load failed for %s/%s: %s",
                           what, secret_type_label, provider_label, exc)
            return (None,)
        return row if row is not None else (None,)


# The process-wide registry.
SECRET_REGISTRY = SecretRegistry()


def get_serving_endpoint(
        provider_label: str, secret_type_label: str, *,
        ttl_sec: float = DEFAULT_TTL_SEC) -> Optional[ServingEndpoint]:
    """Module-level delegate over
    :meth:`SECRET_REGISTRY.get_serving_endpoint` — the export the
    local-model host lanes resolve their surface endpoint + model +
    Bearer through."""
    return SECRET_REGISTRY.get_serving_endpoint(
        provider_label, secret_type_label, ttl_sec=ttl_sec)


# The process-wide registry.
SECRET_REGISTRY = SecretRegistry()


def get_secret(provider_label: str, secret_type_label: str,
               *, ttl_sec: float = DEFAULT_TTL_SEC) -> Optional[str]:
    """Module-level delegate over :meth:`SECRET_REGISTRY.get` — the
    export every provider's key fallback uses."""
    return SECRET_REGISTRY.get(provider_label, secret_type_label,
                               ttl_sec=ttl_sec)


def get_default_model(provider_label: str, secret_type_label: str = "llm",
                      *, ttl_sec: float = DEFAULT_TTL_SEC) -> Optional[str]:
    """Module-level delegate over
    :meth:`SECRET_REGISTRY.get_default_model` — the export every chat
    provider's no-model default uses (the hardcoded DEFAULT_MODEL
    constants' successor: the model comes from the registry, an
    explicitly passed model still wins)."""
    return SECRET_REGISTRY.get_default_model(
        provider_label, secret_type_label, ttl_sec=ttl_sec)
