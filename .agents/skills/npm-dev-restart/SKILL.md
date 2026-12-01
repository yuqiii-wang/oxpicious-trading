---
name: npm-dev-restart
description: How to detect a stale data_viz dev server (Vite 5173 + Express API 3001 under `npm run dev`) and restart it cleanly on this Windows host. Use whenever a data_viz page or API returns 500 or serves stale data, an API/UI change does not show up in the running stack, a fix that looks correct on disk still errors the same way, HMR/websocket stops refreshing the page, or the user says "npm dev is not refreshing" / "restart npm dev" — check dev-server staleness BEFORE deep-debugging the error.
---

# npm dev staleness check + restart (Vite 5173 + Express API 3001)

## The stack and what refreshes on its own

`npm run dev` in `data_viz/` = `concurrently` running two servers:

- **Vite** (`vite`, port 5173) — HMR live-refreshes everything under
  `data_viz/src` on save. It also auto-restarts itself when
  `vite.config.ts` changes.
- **Express API** (`nodemon` → `tsx api/server.ts`, port 3001) — nodemon
  restarts it on any change to `api/**/*` with extension
  `ts,mts,js,json` (see `data_viz/nodemon.json`).
- **SQL templates** (`database/sql_views/*.sql`, `database/sql_writes/*.sql`)
  — mtime-checked on every read by `data_viz/api/lib/sql-views.ts`, so
  edits hot-apply with NO restart.

## What does NOT refresh — restart required

- `.env` — dotenv is read once at process start, and nodemon's extension
  list does not include env files. An `.env` edit needs a manual restart.
- New npm dependencies / `npm install` / branch switch under a live
  server — the long-lived tsx process keeps executing its already-loaded
  modules and pre-bundled deps.
- A half-dead or crash-looped server still holding the port — nodemon
  itself died, or `tsx api/server.ts` crashed after boot and the error
  state is frozen.
- Vite serving stale pre-bundled deps (`node_modules/.vite`) after dep
  changes — restart with `npm run client:dev -- --force` to clear the
  cache.

## On a 500 — check staleness BEFORE deep-debugging

A 500 always has a stack trace in the Express stdout (the terminal /
background task running `npm run dev`; the API also writes unhandled
errors to `monitor.caution_log` → Monitor → Cautions). Read it first,
then classify:

1. **Trace matches the code on disk** → real bug, debug the code.
2. **Trace shows OLD code** — line numbers that don't match the file,
   symbols/routes that were renamed or removed, an error that repeats
   verbatim after a fix that is clearly correct on disk, or a route 404
   for a handler that exists → **the dev server is stale. Restart it.**
3. **The fix landed in a file nodemon does not watch** (`.env`, deps,
   tsconfig) → **restart required regardless.**

Do not substitute a restart for reading the error — but do not
deep-debug a trace that disagrees with the code on disk either.

## Restart procedure (Windows, Git Bash)

Kill the trees — nodemon MUST die or it respawns tsx the moment its
child is killed. Find the listeners first:

```
netstat -ano | grep -E ":(5173|3001)" | grep LISTEN
```

One PID per port. Resolve the parents one level up
(`Get-CimInstance Win32_Process -Filter 'ProcessId=<pid>'`) to find the
**nodemon** process (command line `...\nodemon\bin\nodemon.js`) and the
**vite wrapper** (cmd/npm chain above the `vite.js` process), then
tree-kill both — the concurrently/npm parents above exit on their own:

```
taskkill //F //T //PID <nodemon-pid>
taskkill //F //T //PID <vite-wrapper-pid>
netstat -ano | grep -E ":(5173|3001)" | grep LISTEN || echo "PORTS FREE"
```

If the user started `npm run dev` in their own terminal, killing frees
the ports and their terminal shows the exit — say so, then start the
replacement as a background task:

```
cd E:/oxpicious-trading/data_viz && npm run dev     # run_in_background
```

## Verify — poll, don't sleep a fixed time

```
for i in $(seq 1 12); do
  netstat -ano | grep -E ":(5173|3001)" | grep -q LISTEN && break
  sleep 2
done
```

Then read the fresh dev log and expect all three lines:

- `Server ready on port 3001`
- `VITE v6.x.x  ready in ...` with `Local: http://localhost:5173/`
- `[monitor/boot] all 25 always-on services are up — nothing to start`

Finally, re-send the ORIGINAL failing request from the UI page (browser
tooling — never curl/fetch from the shell, per the dev conventions) and
check the fresh Express stdout for the new outcome.
