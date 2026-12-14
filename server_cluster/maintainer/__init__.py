"""server_cluster.maintainer — the cluster's maintenance area (2026-11).

A resident FastAPI that owns the cluster's schedules: the daily
maintenance jobs (03:30), the 07:00 fleet bring-up + morning data
audit, the 07:15 missing-session backfill, the 12:00 crypto tier, the
Saturday 05:00 non-daily backfill and 20:00 weekend tiers, the 21:00
nightly pipeline chain — plus the resident-process EXECUTOR, the
cache-watermark drop, and, since 2026-12-06, the STARTUP CATCH-UP
(:mod:`.catch_up`): on every start, re-check each scheduled job's
``monitor.service_audit`` trail against its most recent passed fire,
queue the fires that found no live server and run them
highest-``catch_up_priority`` first.

Jobs register on the
:class:`~server_cluster.maintainer.scheduler.MaintenanceScheduler`; the
``/jobs`` surface lists them and can fire one on demand.
"""
SERVICE = "server_cluster.maintainer"
