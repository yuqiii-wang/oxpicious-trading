"""The monthly signal rules-review pass's tracking state — the rules
FINGERPRINT the gate diffs and the ``analysis.signal_rule_state`` store
it diffs against.

THE PROBLEM THIS SOLVES: the signals tier's incremental skip
(``run.family_is_current``) is HORIZON-based only — a family with a live
rules scope that reaches its value-source horizon skips, whether the
rule definition behind those rows is the current one or a stale one.
Every mirror of a rule definition (``signal_rules.rule_params``, the
history rows) is rewritten by the nightly run under whatever definition
is in the tree at that moment, so no mirror can tell whether the
definition CHANGED since the last monthly review. The store here is
written ONLY by the monthly gate, after a successful child run — its
rows are the "as of the last monthly pass" image. The gate diffs the
current definition against it: changed (or no baseline yet) → that
family goes out in the child run WITH ``--force`` (its scopes purged
and rebuilt — the rules and the history replay re-emitted under the new
definition, the performance snapshot re-stamped at the current
horizon); unchanged → the plain incremental run.

THE FINGERPRINT mirrors ``strategy._common.incremental
.config_fingerprint`` (the trained-config provenance hash, 2026-11-28)
and ``analysis.analysis_signals.valuation_monthly.state`` (the monthly premium pass's
gate, the direct precedent): canonical JSON (sorted keys, no whitespace)
→ sha256 hex. It is built per FAMILY over four components:

- ``config`` — the constant VALUES of ``analysis_signals.config`` split
  into the family's OWN constants (a documented name-prefix map) and the
  SHARED ones (the gate/pool/reject/no-action bars, the
  forward blend, the fetch vocabulary — anything unmatched lands shared,
  the conservative direction: an unknown constant rides every family's
  fingerprint so its change can never slip through). Values are read at
  runtime, so a comment/wording edit in the config module registers
  nothing and a value edit always does.
- ``engine`` / ``fetch`` — the family's engine package (derived from the
  registry entries' defining modules, so the money-flow four share one
  package digest) and its fetch-input module(s). Hashed COMMENT- AND
  DOCSTRING-INSENSITIVELY (``ast.unparse`` with docstrings stripped):
  prose edits do not force rebuilds, code edits always do. The relative
  path rides the hash, so a file move registers too.
- ``shared_code`` — the measurement machinery every family runs through
  (``rule_base`` / ``evaluation`` / ``reject`` / the variant gates / the
  no-action overlay / ``run.py`` / the registry) and the trends
  classifier (a ``analysis.trends`` change re-stamps every cell's trend
  split — the same surface whose edits historically needed a manual
  ``--force`` to land).

A change to the computation that none of these carry must bump
``config.RULES_VERSION`` to be seen (the valuation gate's escape hatch).
"""
from __future__ import annotations

import ast
import hashlib
import importlib
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from pydantic import BaseModel

from _common.labels import SIGNAL_TYPE_CODE
from _common.sql_views import render_sql_view
from _common.sql_writes import load_sql_write

from analysis.analysis_signals import config
from analysis.analysis_signals.engines.signal_families import (
    SIGNAL_FAMILY_ENTRIES,
)

_SELECT = "analysis/signals_monthly/state/stored_fingerprints"
_UPSERT = "analysis/signals_monthly/state/upsert_fingerprints"

_PKG_ROOT = Path(config.__file__).resolve().parent.parent
_TRENDS_ROOT = _PKG_ROOT.parents[1] / "analysis" / "trends"


def _canonical_json(obj: Any) -> str:
    """Stable text of a JSON value (sorted keys, no whitespace) — the
    strategy runner's config-fingerprint construction."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=repr)


# ---------------------------------------------------------------------------
# the config-constant attribution — the family's OWN constants vs the
# shared ones. A name matches a family when it starts with one of the
# family's prefixes; the money-flow constants ride all four money-flow
# families (one shared vocabulary, four emitters). Anything unmatched —
# and everything in _SHARED_CONSTANT_NAMES, the fetch vocabulary whose
# prefixes LOOK family-local but every family's fetch reads — lands in
# the SHARED bucket that rides EVERY family's fingerprint: an unknown
# constant can never slip through the gate unnoticed (its change forces
# every family, never none).
# ---------------------------------------------------------------------------
_FAMILY_CONFIG_PREFIXES: dict[str, tuple[str, ...]] = {
    "mov_rsi": ("RSI_",),
    "bollinger": ("BOLL_",),
    "ma_cross": ("MA_CROSS_", "MA_GDEPTH_", "MA_RETEST_", "BREADTH_"),
    "momentum": ("MOMENTUM_",),
    "rf_break": ("RF_",),
    "rebound": ("REBOUND_",),
    "macd": ("MACD_",),
    "crowdedness": ("CROWD_",),
    "volatility": ("VOL_",),
    "vwap": ("VWAP_", "MONEY_FLOW_", "DIV_"),
    "mfi": ("MFI_", "MONEY_FLOW_", "DIV_"),
    "cmf": ("CMF_", "MONEY_FLOW_", "DIV_"),
    "ad": ("AD_", "MONEY_FLOW_", "DIV_"),
    "seesaw": ("SS_",),
    "hedge_pairs": ("HP_", "PF_"),
    # the options families share the OPTIONS_* universe vocabulary
    "options_vix": ("OVIX_", "OPTIONS_"),
    "options_wall": ("OW_", "OPTIONS_"),
}

# the fetch-layer vocabularies whose prefixes look family-local but are
# read across the families (the RSI/BOLL/MA column windows every fetch
# builds) — forced into the shared bucket.
_SHARED_CONSTANT_NAMES = frozenset(
    {"RSI_WINDOWS", "BOLL_WINDOWS", "MA_WINDOWS"})


def _config_buckets() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """The config module's UPPER_CASE constants split into the per-family
    buckets (name → value) and the shared one. Deterministic: names in
    sorted order, values JSON-canonical at hash time."""
    family: dict[str, dict[str, Any]] = {
        label: {} for label in SIGNAL_FAMILY_ENTRIES}
    shared: dict[str, Any] = {}
    for name in sorted(vars(config)):
        if not name.isupper() or name.startswith("_"):
            continue
        value = getattr(config, name)
        if name in _SHARED_CONSTANT_NAMES:
            shared[name] = value
            continue
        owners = [label for label, prefixes in
                  _FAMILY_CONFIG_PREFIXES.items()
                  if name.startswith(prefixes)]
        if owners:
            for label in owners:
                family[label][name] = value
        else:
            shared[name] = value
    return family, shared


# ---------------------------------------------------------------------------
# the code digests — comment- and docstring-insensitive source hashes.
# The engines' docstrings carry the change-history prose (dated
# user-directed notes), so raw file hashing would force a family's
# rebuild on a reword; ast.unparse with docstrings stripped hashes the
# CODE only. The relative path rides the hash (a file move registers).
# ---------------------------------------------------------------------------

def _strip_docstrings(tree: ast.AST) -> ast.AST:
    """Drop every module/class/function docstring (a leading string
    expression) — prose, not semantics. A body left empty by the strip
    grows a ``Pass`` so the tree stays valid."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                node.body = body[1:] or [ast.Pass()]
    return tree


def _normalized_source(path: Path) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return ast.unparse(_strip_docstrings(tree))


def _py_files(root: Path) -> list[Path]:
    return [p for p in sorted(root.rglob("*.py"))
            if "__pycache__" not in p.parts]


def _code_digest(paths: Iterable[Path]) -> str:
    hasher = hashlib.sha256()
    expanded: list[Path] = []
    for path in paths:
        expanded.extend(_py_files(path) if path.is_dir() else [path])
    for path in sorted(expanded):
        if not path.is_file():
            raise FileNotFoundError(
                f"signals_monthly fingerprint: tracked source missing "
                f"({path}) — the tracked surface moved; update "
                f"analysis/signals_monthly/state.py")
        hasher.update(
            path.relative_to(_PKG_ROOT.parents[1]).as_posix()
            .encode("utf-8"))
        hasher.update(_normalized_source(path).encode("utf-8"))
    return hasher.hexdigest()


def _engine_package_files(label: str) -> list[Path]:
    """The family's engine package — derived from the registry entries'
    DEFINING modules (no name map to drift): the entry classes' packages
    resolve to one directory each, the money-flow four to the same one."""
    dirs: set[Path] = set()
    for entry in SIGNAL_FAMILY_ENTRIES[label]:
        module = importlib.import_module(entry.__module__)
        dirs.add(Path(module.__file__).resolve().parent)
    return [p for d in sorted(dirs) for p in _py_files(d)]


# the fetch-input module(s) per family (the value-source readers) —
# _shared.py / the fetch package inits / regimes.py ride SHARED_FETCH
# into every family.
_FAMILY_FETCH_MODULES: dict[str, tuple[str, ...]] = {
    "mov_rsi": ("_mov_rsi.py",),
    "bollinger": ("_boll_std.py",),
    "ma_cross": ("_ma_cross.py",),
    "momentum": ("_momentum.py",),
    "rf_break": ("_rf_break.py",),
    "rebound": ("_rebound.py",),
    "macd": ("_macd.py",),
    "crowdedness": ("_crowdedness.py",),
    "volatility": ("_volatility.py",),
    "vwap": ("_money_flow.py",),
    "mfi": ("_money_flow.py",),
    "cmf": ("_money_flow.py",),
    "ad": ("_money_flow.py",),
    "seesaw": ("_seesaw.py",),
    "hedge_pairs": ("_hedge_pairs.py", "_hedge_pairs_debt.py"),
    "options_vix": ("_options.py",),
    "options_wall": ("_options.py",),
}
_SHARED_FETCH_FILES: tuple[Path, ...] = (
    _PKG_ROOT / "fetch" / "__init__.py",
    _PKG_ROOT / "fetch" / "regimes.py",
    _PKG_ROOT / "fetch" / "inputs" / "__init__.py",
    _PKG_ROOT / "fetch" / "inputs" / "_shared.py",
)

# the measurement machinery every family runs through + the trends
# classifier (a trends change re-stamps every cell's split). __main__.py
# (CLI surface) and audit.py (the post-write checker — it reads rows, it
# does not change them) are deliberately NOT tracked.
_SHARED_CODE_FILES: tuple[Path, ...] = (
    _PKG_ROOT / "__init__.py",
    _PKG_ROOT / "run.py",
    _PKG_ROOT / "engines" / "__init__.py",
    _PKG_ROOT / "engines" / "rule_base.py",
    _PKG_ROOT / "engines" / "evaluation.py",
    _PKG_ROOT / "engines" / "reject.py",
    _PKG_ROOT / "engines" / "_variant_base.py",
    _PKG_ROOT / "engines" / "signal_families" / "__init__.py",
    _PKG_ROOT / "engines" / "data_definitions",
    _PKG_ROOT / "engines" / "_pe_boost",
    _PKG_ROOT / "engines" / "_ohlcv_boost",
    _PKG_ROOT / "engines" / "no_action",
    *_SHARED_FETCH_FILES,
) + tuple(_py_files(_TRENDS_ROOT))


class RunDecision(BaseModel):
    """The gate's verdict — the families whose child run goes out with
    ``--force`` (empty = the plain incremental run) plus the why (logged
    into the step's job log so the monthly pass is auditable)."""

    force_families: list[str]
    reason: str


class RuleDefinitionFingerprints:
    """The CURRENT fingerprint of each tracked family's rule definition —
    what the run would build under, computed in-process from the config
    constants, the engine/fetch code and the shared machinery."""

    @classmethod
    def of(cls, family_labels: Sequence[str]) -> dict[str, str]:
        family_constants, shared_constants = _config_buckets()
        shared_code = _code_digest(_SHARED_CODE_FILES)
        out: dict[str, str] = {}
        for label in family_labels:
            payload: dict[str, Any] = {
                "rules_version": config.RULES_VERSION,
                "config": {
                    "family": family_constants[label],
                    "shared": shared_constants,
                },
                "engine": _code_digest(_engine_package_files(label)),
                "fetch": _code_digest(
                    [p for name in _FAMILY_FETCH_MODULES[label]
                     for p in [_PKG_ROOT / "fetch" / "inputs" / name]]
                    + list(_SHARED_FETCH_FILES)),
                "shared_code": shared_code,
            }
            out[label] = hashlib.sha256(
                _canonical_json(payload).encode("utf-8")).hexdigest()
        return out


class RuleStateStore:
    """Read/write of ``analysis.signal_rule_state`` — the gate's own
    snapshot of the fingerprints the last successful monthly pass ran
    under. Addressed by the tracked families' label codes (the SMALLINT
    ``signal_type`` domain); never written by the nightly run."""

    def __init__(self, conn) -> None:
        self._conn = conn

    async def stored_fingerprints(
            self, family_labels: Sequence[str]) -> dict[str, str]:
        """The stored fingerprint per requested family; a family with no
        row (no baseline yet) is absent from the result."""
        codes = [SIGNAL_TYPE_CODE[label] for label in family_labels]
        rendered = render_sql_view(_SELECT, signal_types=codes)
        rows = await self._conn.fetch(rendered.sql, *rendered.params)
        by_code: Mapping[int, str] = {
            r["signal_type"]: r["rules_fingerprint"] for r in rows}
        return {label: by_code[SIGNAL_TYPE_CODE[label]]
                for label in family_labels
                if SIGNAL_TYPE_CODE[label] in by_code}

    async def save(self, fingerprints: Mapping[str, str]) -> None:
        """Upsert the tracked families' fingerprints (the post-run
        capture; executemany over the tracked families)."""
        text = load_sql_write(_UPSERT)
        await self._conn.executemany(text, [
            (SIGNAL_TYPE_CODE[label], fingerprint)
            for label, fingerprint in fingerprints.items()])


class RulesReviewGate:
    """Force-vs-incremental from the tracked rules fingerprints.

    Holds the (conn, family_labels) the review is made against;
    :meth:`decide` diffs each tracked family's CURRENT rule fingerprint
    against the one the last successful monthly pass stored and marks
    the changed (or never-baselined) families for ``--force`` — the
    reason names them (the monthly pass's audit line)."""

    def __init__(self, conn, family_labels: Sequence[str]) -> None:
        self._conn = conn
        self._families = list(family_labels)

    async def decide(self) -> RunDecision:
        store = RuleStateStore(self._conn)
        current = RuleDefinitionFingerprints.of(self._families)
        stored = await store.stored_fingerprints(self._families)
        missing = [f for f in self._families if f not in stored]
        if missing:
            return RunDecision(
                force_families=sorted(missing), reason=(
                    f"no tracked baseline for {', '.join(missing)} — "
                    "establishing one under the current rules (full "
                    "--force rebuild)"))
        changed = [f for f in self._families if stored[f] != current[f]]
        if changed:
            return RunDecision(
                force_families=sorted(changed), reason=(
                    f"rule definition adjusted since the last monthly "
                    f"pass for {', '.join(sorted(changed))} — history "
                    "performance rerun (full --force rebuild)"))
        return RunDecision(
            force_families=[], reason=(
                f"rule definitions unchanged since the last monthly "
                f"pass ({', '.join(self._families)}) — incremental run"))
