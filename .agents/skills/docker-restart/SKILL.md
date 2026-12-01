---
name: docker-restart
description: How to diagnose and restart the dead Docker engine / Docker Desktop on this Windows host and bring the oxpicious-trading compose stack back (oxpicious-db, oxpicious-db-replica, oxpicious-py-sandbox). Use whenever docker commands error with a pipe error (dockerDesktopLinuxEngine), "docker is dead", the engine is not responding, containers are down after a reboot or crash, or Docker Desktop hangs — even if the user only says "docker broke" or "restart docker".
---

# Docker engine restart (Windows host + compose stack)

## The stack and what keeps it alive

`database/docker-compose.yml` (project `oxpicious-trading-cluster`) runs three
containers, ALL `restart: unless-stopped` — so once the engine is back, the
containers come back by themselves; only a missing container needs an explicit
`docker compose up -d`:

- `oxpicious-db` — Postgres (supabase/postgres 17), host port 9876, data on
  `E:/docker-data/oxpicious-db-primary` bind mount
- `oxpicious-db-replica` — streaming replica, host port 9877, waits for `db`
  healthy (compose `depends_on: service_healthy`)
- `oxpicious-py-sandbox` — the LLM sandbox runner, host port 8788
  (loopback only), sessions survive on the repo-root `oxpicious-py-sandbox/`
  bind mount (details: `py-sandbox-env` skill)

## NEVER `wsl --shutdown` as the first move

The repo's Python daemons (server cluster servers, `llm_agents.sandbox`
middleware, the resident local-model host) run in WSL `Ubuntu-22.04`, which
shares the WSL2 VM with Docker Desktop's `docker-desktop` distro.
`wsl --shutdown` kills BOTH — restarting docker would take the whole serving
stack down with it. Restarting only Docker's own Windows processes (below)
leaves `Ubuntu-22.04` untouched. `wsl --shutdown` is a LAST resort for an
engine that still won't come up after a clean Desktop restart — warn the user
it also kills the repo daemons before using it, and expect them to need a
restart afterwards.

## Diagnose — two failure modes, different fixes

Run `docker version` first. The client (Windows exe) being fine while the
daemon fails tells you it's the engine, not an install problem:

```
error during connect: ... open //./pipe/dockerDesktopLinuxEngine:
The system cannot find the file specified.
```

Then classify:

1. **Desktop fully stopped** — `tasklist //FI "IMAGENAME eq Docker Desktop.exe"`
   finds no process. Fix: just launch it (step below), skip the kill.
2. **Desktop hung — GUI alive, backend dead** (the 2026-11-29 case): the
   `Docker Desktop.exe` processes exist but `com.docker.backend.exe` (the
   process that serves the engine pipe) is GONE, so the engine pipe does not
   exist. `wsl -l -v` may still show `docker-desktop` as "Running" — a stale
   distro shell, not a working engine. Fix: kill + relaunch (step below).

## Fix — kill only Docker's processes, relaunch Desktop

```
taskkill //F //IM "Docker Desktop.exe" //T
taskkill //F //IM "Docker Desktop Helper.exe" //T
taskkill //F //IM "com.docker.backend.exe" //T
taskkill //F //IM "com.docker.build.exe" //T
```

(`//T` takes the process trees; "not found" for an image is fine — proceed.)
Confirm `tasklist | grep -i docker` is empty, then relaunch:

```
cmd //c start "" "C:\Program Files\Docker\Docker\Docker Desktop.exe"
```

## Wait for the engine — poll, don't sleep a fixed time

Docker Desktop needs ~20–90s to bring the engine up. Poll instead of a blind
sleep so you stop as soon as it's ready:

```
for i in $(seq 1 24); do
  docker version --format '{{.Server.Version}}' >/dev/null 2>&1 && break
  sleep 5
done
```

Still down after ~120s → retry the kill+relaunch once; only then consider
`wsl --shutdown` (see the warning above).

## Verify — containers healthy, not just "Up"

1. `docker ps --filter name=oxpicious --format '{{.Names}}: {{.Status}}'` —
   expect all three `Up ... (healthy)`. Postgres reports `health: starting`
   for a while (its healthcheck runs every 5s with up to 10 retries; the
   replica additionally waits for primary health) — poll until `(healthy)`
   instead of accepting the first `Up`.
2. Sandbox runner: `curl -s http://127.0.0.1:8788/health` — want
   `{"status": "ok", ...}` with the session count (sessions survive restarts
   via the bind mount).
3. Replica actually streaming:
   `docker exec oxpicious-db-replica psql -U postgres -c "SELECT pg_is_in_recovery(), now() - pg_last_xact_replay_timestamp();"`
   — want `t` and a small lag (seconds on a quiet system).
4. A missing container (would show `restart: unless-stopped` was overridden by
   a manual stop): `docker compose -f database/docker-compose.yml up -d` from
   the repo root, then re-verify.
