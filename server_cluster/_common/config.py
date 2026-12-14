"""server_cluster._common.config — the cluster's typed configuration.

Pydantic models (repo convention) with the llm-area host three-layer
resolution — CODE DEFAULTS ← ``cluster_config.json`` ← CLI args — so the
checked-in JSON stays the operator-facing source of record and every
field still has a working default (a missing/malformed file must never
stop a resident server; same tolerance contract as the service_config
tree in ``_common.service_heartbeat``).

The five areas are defined wholesale by :data:`DEFAULT_AREAS` (ports
continue the resident-loopback scheme 8765–8775; module prefixes match
the pipeline-area taxonomy of ``_common/service_heartbeat.py``;
residents are the area's supervised always-on children — the downloader
supervises the five stream pollers (migrated from MONITORED_SERVICES
2026-11) and the monitor supervises the other seven cluster SERVERS plus
the six infra daemons plus the stream WATCHDOG itself (the 2026-11
resident migration, completed: every always-on process but the boot-hook
root is a resident; the watchdog keeps the monitor as its own
heartbeat-scan charge, so the pair revives each other — a server still
never supervises itself). A ``cluster_config.json`` section MERGES over its
area's defaults field-by-field, so the JSON usually only pins ports and
overrides resident desired states; runtime desired-state drift persists
separately under the gitignored ``server_cluster/_state/`` (see
:mod:`.resident_supervisor`).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

PACKAGE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PACKAGE_DIR / "cluster_config.json"

# Gitignored runtime-state dir (resident desired-state drift) — a source
# edit must never ship operator state, and a fresh clone must boot.
STATE_DIR = PACKAGE_DIR / "_state"

DEFAULT_HOST = "127.0.0.1"


class ResidentSpec(BaseModel):
    """One always-on child process the area server supervises: identity +
    the desired state the supervisor converges to."""

    service: str = Field(
        description="The child's dotted module path — also its heartbeat "
        "service name (the child registers itself via autoregister on "
        "start; the supervisor's liveness check is pid + service).")
    desired: Literal["running", "stopped"] = Field(
        default="running",
        description="The state the supervisor converges to; a manual stop "
        "flips this to stopped (persisted in the state file) so a stopped "
        "resident stays stopped across server restarts.")


class AreaConfig(BaseModel):
    """One area server: identity, bind, area ownership, residents, and
    the lifecycle policy knobs (the watchdog's crash-loop values as
    defaults)."""

    area: str = Field(description="The area key (downloader/builder/"
                      "analyzer/strategist/llm) — also the package name.")
    service: str = Field(description="This server's dotted module path — "
                         "the heartbeat service name (spawn contract).")
    module_prefixes: list[str] = Field(
        description="Dotted module prefixes this server accepts as jobs "
        "(the area's cmd ownership).")
    host: str = Field(default=DEFAULT_HOST,
                      description="uvicorn bind host (loopback only — "
                      "the cluster serves the local Express API).")
    port: int = Field(ge=1, le=65535)
    residents: list[ResidentSpec] = Field(
        default_factory=list,
        description="The area's supervised always-on children.")
    # --- lifecycle policy (mirrors stream_watchdog's burst guard) -------
    poll_interval_s: float = Field(
        default=5.0, ge=1.0,
        description="Registry sweep + resident supervision cadence.")
    stop_grace_s: float = Field(
        default=10.0, ge=1.0,
        description="SIGTERM → SIGKILL grace for job/resident stops (the "
        "child's own heartbeat exit hooks need the window to record).")
    crash_burst_limit: int = Field(
        default=3, ge=1,
        description="Resident restarts within the burst window before the "
        "supervisor backs off (crash-loop guard).")
    crash_burst_window_s: float = Field(default=900.0, ge=1.0)
    crash_backoff_s: float = Field(
        default=600.0, ge=1.0,
        description="How long a crash-looped resident waits before the "
        "supervisor tries again.")
    hung_after_s: float = Field(
        default=1800.0, ge=1.0,
        description="A RUNNING resident whose heartbeat beat is older "
        "than this is WEDGED (the heartbeat thread is independent of "
        "the work loop — a stale beat with a live pid means stuck I/O, "
        "not a dead process) and the supervisor's hung pass terminates "
        "+ restarts it; past STALE_AFTER_S but below this it alerts "
        "only. The stream watchdog's HUNG_AFTER_S rule, resident-tier.")
    # --- registry bounds -------------------------------------------------
    finished_history_size: int = Field(
        default=256, ge=1,
        description="Bounded finished-run store (LRU; the Express API "
        "fetches results right after completion, never hours later).")
    log_tail_bytes: int = Field(
        default=262144, ge=1024,
        description="How much of a run's service log the result endpoint "
        "returns as its output tails.")
    # --- workload watch (monitor area) + recycle (maintainer area) -------
    # The continuous high-workload rule (2026-12-08, user-directed): a
    # process high on CPU or GPU for one CONTINUOUS hour is recycled by
    # the maintainer — killed, two minutes' rest, restarted. The monitor
    # server's WorkloadWatch reads the knobs below (any sample BELOW a
    # threshold resets that process's clock); the maintainer's recycle
    # face honors recycle_wait_s for the kill→restart gap.
    high_cpu_cores: float = Field(
        default=0.75, gt=0.0, le=64.0,
        description="Workload watch: a process sample counts as CPU-high "
        "when its beat cpu_pct (percent of the whole machine) translates "
        "to at least this many busy CORES (the ps/top convention — a "
        "single-core spin on a 24-core machine reads ~4% machine-wide). "
        "Default 0.75 cores: a steady three-quarters of one core for one "
        "continuous hour.")
    high_gpu_util_pct: float = Field(
        default=70.0, gt=0.0, le=100.0,
        description="Workload watch: a process sample counts as GPU-high "
        "when the host reporter's device-wide utilization at that minute "
        "is at least this percent AND the process's pid held GPU memory "
        "at the sample (per-process GPU utilization is not observable "
        "under WSL — the pid-membership attribution is device-coarse).")
    high_sustain_s: float = Field(
        default=3600.0, ge=60.0,
        description="Workload watch: how long a process must stay "
        "continuously high before the maintainer recycle fires (the "
        "user's one hour). ANY sample below a threshold resets the "
        "process's clock; a gap of MISSING samples up to "
        "streak_gap_s is tolerated (a lost beat is not a rest).")
    streak_gap_s: float = Field(
        default=200.0, ge=0.0,
        description="Workload watch: the largest gap between two "
        "consecutive HIGH samples that keeps the streak alive (3 beats at "
        "the 60s cadence — a DB hiccup must not reset a real hour).")
    workload_scan_s: float = Field(
        default=120.0, ge=30.0,
        description="Workload watch: cadence of the monitor server's "
        "detector pass (the audit gains ~2 rows per service between "
        "passes at the 60s beat).")
    recycle_cooldown_s: float = Field(
        default=7200.0, ge=0.0,
        description="Workload watch: minimum time between two recycle "
        "requests for the SAME service — bounds a kill-restart flap when "
        "a service ramps high again right after a recycle.")
    recycle_wait_s: float = Field(
        default=120.0, ge=1.0,
        description="Maintainer recycle: seconds between the kill leg and "
        "the restart leg (the user's two minutes — VRAM release / "
        "machine settle). The plan survives a maintainer restart via the "
        "_state pending-recycles file.")
    # --- restart execution -----------------------------------------------
    # DEPRECATED 2026-11-21 (control unification plan Phase 2 — executor
    # demotion): the maintainer is back to clock + janitor + EMERGENCY
    # spawn only, and every supervisor spawns its own residents in
    # process (the flag is false for every area). The field and the
    # delegate wiring stay through the observation window, then go away
    # with maintainer_client.restart_via_maintainer.
    restart_via_maintainer: bool = Field(
        default=False,
        description="DEPRECATED 2026-11-21, false everywhere: when true, "
        "this server's resident restarts are DELEGATED over HTTP to the "
        "maintainer server (POST /processes/{service}/restart) with the "
        "in-process spawn as fallback. The executor demotion returned "
        "restart execution to the scope supervisor (whoever configures "
        "a child also spawns it); the maintainer keeps ONE direct-control "
        "path — the emergency spawn gated on the scope server being "
        "unreachable.")


def _default_area(area: str, port: int, prefixes: list[str],
                  residents: Optional[list[ResidentSpec]] = None
                  ) -> AreaConfig:
    """One default area — the service name IS ``server_cluster.<area>``
    (the watchdog's spawn contract)."""
    return AreaConfig(
        area=area, service=f"server_cluster.{area}",
        module_prefixes=prefixes, port=port,
        residents=[r.model_copy() for r in (residents or [])])


# The five known areas — the checked-in registry (a cluster_config.json
# section merges over its area field-by-field; unknown sections warn and
# are ignored). The stream pollers moved here from
# _common/service_heartbeat.MONITORED_SERVICES: two-level supervision —
# the stream watchdog watches the servers, the downloader watches
# the pollers. The ``llm`` area (migrated from
# llm_agents.local_model_host 2026-11) serves its OWN model-host app
# (server_cluster/llm — chat/systemone/tokenization/models-admin/ops),
# NOT the shared jobs surface, so it owns no module prefixes and has no
# residents; its host_config.json stays the model/bind/lifecycle source
# of record (this entry is the cluster-tier port record).
STREAM_POLLERS = [
    ResidentSpec(service=f"downloads.stream.{ex}.price")
    for ex in ("sse", "szse", "bse", "csindex", "cnindex")
]

# The other seven cluster SERVERS are the monitor area's residents
# (migrated from _common/service_heartbeat.MONITORED_SERVICES 2026-11 —
# the same move the stream pollers made): the monitor server supervises
# them via its ResidentSupervisor (desired state, crash backoff,
# persisted manual stops, adoption of externally started instances).
# ``server_cluster.monitor`` is NOT in the list — a server cannot
# supervise itself, so it stays the stream watchdog's own charge (the
# chain: WSL boot → stream_watchdog → monitor → residents). The spawn
# contract is unchanged: the service name IS the ``python -m`` module.
SERVER_RESIDENTS = [
    ResidentSpec(service=f"server_cluster.{area}")
    for area in ("downloader", "builder", "analyzer", "strategist",
                 "llm", "config", "maintainer")
]

# The seven infra daemons are monitor-area residents too (migrated from
# _common/service_heartbeat.MONITORED_SERVICES 2026-11 — the same move
# the pollers and the seven servers made, completing the resident
# migration): the DB samplers (db_health / db_table_audit / sql_audit),
# the computer-hardware sampler (computer_monitor — the Computer tab's
# feed, 2026-12) and the llm_agents daemons (mcp / sandbox / deep_agents
# server) — all under the monitor area's module prefixes, same "service
# name IS the python -m module" spawn contract.
INFRA_RESIDENTS = [
    ResidentSpec(service=service)
    for service in (
        "database.db_health",
        "database.db_table_audit",
        "database.sql_audit",
        "database.computer_monitor",
        "llm_agents.mcp",
        "llm_agents.sandbox",
        "llm_agents.deep_agents.server",
    )
]

# The stream watchdog itself is the monitor area's resident (the
# migration's last step): the WSL boot hook starts it, the monitor's
# supervisor ADOPTS the running instance (the /proc scan) — and revives
# it when it dies, instead of the fleet waiting for the next boot or the
# daily bring-up. The pair is mutual: the watchdog keeps the monitor as
# its own heartbeat-scan charge (the registry's last entry), the monitor
# holds the watchdog's life as a resident — each revives the other;
# neither supervises itself. (String hardcoded — config stays
# import-light; the canonical name is service_heartbeat.WATCHDOG_SERVICE.)
WATCHDOG_RESIDENTS = [ResidentSpec(service="database.stream_watchdog")]

DEFAULT_AREAS: dict[str, AreaConfig] = {
    # downloader + monitor are the two areas with residents. 2026-11-21
    # executor demotion (control unification plan Phase 2): both spawn
    # their residents IN PROCESS again — whoever configures a child also
    # spawns it; the maintainer keeps only the emergency spawn (gated on
    # the scope server being unreachable). The 2026-11-13
    # detection/execution split's central-executor window is closed.
    "downloader": _default_area("downloader", 8769, ["downloads."],
                                residents=STREAM_POLLERS),
    "builder": _default_area("builder", 8770, ["builds."]),
    # text.* rides the analyzer too — the news-corpus analysis pipelines
    # (moved from analysis.* 2026-11-29 to mirror the UI Text tab).
    "analyzer": _default_area("analyzer", 8771, ["analysis.", "text."]),
    "strategist": _default_area("strategist", 8772,
                                ["strategy.", "live."]),
    "llm": _default_area("llm", 8767, []),
    # Ops area (2026-11): owns the always-on infrastructure modules the
    # data_viz API used to spawn locally — the shared jobs surface runs
    # database.*/llm_agents.*/test.* modules over HTTP; its own routers
    # add the fleet health check, resident aggregation, the ensure-up
    # bring-back, and the orchestration tier runner. (The daily 07:00
    # bring-up schedule moved to the maintainer area 2026-11 —
    # maintainer/bring_up.py.) Its RESIDENTS are everything always-on
    # except the boot-hook root: the other seven cluster SERVERS
    # (SERVER_RESIDENTS), the six infra daemons (INFRA_RESIDENTS) and
    # the stream watchdog itself (WATCHDOG_RESIDENTS — the mutual pair;
    # the monitor is the watchdog's last heartbeat-scan charge).
    "monitor": _default_area("monitor", 8773,
                             ["database.", "llm_agents.", "test."],
                             residents=SERVER_RESIDENTS + INFRA_RESIDENTS
                             + WATCHDOG_RESIDENTS),
    # Read-only configuration area (2026-11): serves the service catalog
    # (the service_config tree + per-area residents),
    # the orchestration step files, and the cluster topology as JSON — the
    # UI API reads configuration over HTTP instead of from disk/DB.
    # Serves its OWN lean app (no jobs surface, no residents), like llm.
    "config": _default_area("config", 8774, []),
    # Maintenance area (2026-11): the cluster's resident janitor —
    # periodic maintenance jobs on a daily schedule (03:30 Asia/Shanghai,
    # env MAINTAINER_FIRE_AT): the log cleanup (logs/ files and date dirs
    # older than one month) today, plus the daily 07:00 China-time fleet
    # bring-up (env MAINTAINER_BRING_UP_AT) migrated from the monitor
    # area — it fires the monitor's POST /residents/ensure-up and audits
    # the pass to monitor.service_audit. Serves its OWN lean app (no jobs
    # surface), like config; the API lists the job catalogue with each
    # job's last result and can fire one on demand. It is itself one of
    # SERVER_RESIDENTS — a monitor-area supervised child.
    "maintainer": _default_area("maintainer", 8775, []),
}


class ClusterConfig(BaseModel):
    """The whole cluster: one config section per area server."""

    areas: dict[str, AreaConfig] = Field(
        default_factory=lambda: {
            name: cfg.model_copy(deep=True)
            for name, cfg in DEFAULT_AREAS.items()})

    @classmethod
    def load(cls, path: Optional[str | Path] = None) -> "ClusterConfig":
        """Defaults ← JSON file (default cluster_config.json beside this
        package; absent/malformed → pure defaults with a warning). Each
        present area section REPLACES its defaults field-by-field (a
        plain dict merge over ``model_dump``); CLI overrides are applied
        on the returned instance's chosen area by the caller
        (``__main__``)."""
        cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
        try:
            doc = json.loads(cfg_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            logger.info("server cluster: no config file at %s — using "
                        "built-in defaults", cfg_path)
            return cls()
        except (OSError, ValueError) as exc:
            logger.warning("server cluster: config file %s unreadable "
                           "(%r) — using built-in defaults", cfg_path, exc)
            return cls()
        if not isinstance(doc, dict):
            logger.warning("server cluster: config file %s is not an "
                           "object — using built-in defaults", cfg_path)
            return cls()
        cfg = cls()
        for area, section in doc.items():
            base = cfg.areas.get(area)
            if base is None:
                logger.warning("server cluster: config section %r names "
                               "no known area — ignored", area)
                continue
            merged = {**base.model_dump(), **(section if isinstance(
                section, dict) else {})}
            try:
                cfg.areas[area] = AreaConfig.model_validate(merged)
            except Exception as exc:  # noqa: BLE001 — never block the resident
                logger.warning("server cluster: config section %r invalid "
                               "(%r) — area keeps built-in defaults",
                               area, exc)
        return cfg

    def area(self, area: str) -> AreaConfig:
        """The one area's config (KeyError on an unknown area — the
        launcher only asks for its own)."""
        return self.areas[area]
