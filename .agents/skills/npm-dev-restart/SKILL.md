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

## A BLANK PAGE, or a change not showing — an EMPTY / STALE module
## transform (TOUCH it — no restart) (2026-12-16)

After an in-place write of a file under `data_viz/src` (a byte-level /
scripted rewrite especially, but the editor path too), Vite's transform
cache can hold:

- **an EMPTY module** — the watcher caught the file between truncate
  and write. The app renders BLANK: `#root` has no children and no Vite
  error overlay; a dynamic import of `/src/main.tsx` throws
  `SyntaxError: The requested module '/src/…/X.tsx' does not provide an
  export named 'default'`.
- **a STALE module** — the file's OLDER complete version (the last
  edit(s) missing) while the disk holds the new code; the page works and
  silently runs the old logic.

Neither needs a restart: `touch <file>` (Git Bash bumps the mtime →
Vite invalidates and re-transforms), then reload. CONFIRM the served
module before judging the page — fetch it in the page's own context and
check it carries the NEW runtime identifiers and a plausible length:

```js
const t = await (await fetch('/src/…/File.tsx', { cache: 'no-store' })).text();
// ~180 bytes holding only a sourceMappingURL comment = the EMPTY transform
// missing a new identifier                 = the STALE one
```

Check a runtime identifier, never a type-only one (an interface field
never appears in a transform — esbuild strips types). Met on 2026-12-16:
`SignalTrendPanel.tsx` served EMPTY (blank app) and
`SignalRulesPanel.tsx` served STALE (the window token missing while the
file on disk was correct) — a UI verification that ran on the stale
module passed for the wrong reason. After any batch of `data_viz/src`
edits, run this served-module check ONCE before the UI pass.

## On a 500 — check staleness BEFORE deep-debugging

A 500 answered by the API has a stack trace in the Express stdout (the
terminal / background task running `npm run dev`; the API also writes
unhandled errors to `monitor.caution_log` → Monitor → Cautions). Read
it first, then classify:

1. **Trace matches the code on disk** → real bug, debug the code.
2. **Trace shows OLD code** — line numbers that don't match the file,
   symbols/routes that were renamed or removed, an error that repeats
   verbatim after a fix that is clearly correct on disk, or a route 404
   for a handler that exists → **the dev server is stale. Restart it.**
3. **The fix landed in a file nodemon does not watch** (`.env`, deps,
   tsconfig) → **restart required regardless.**

Do not substitute a restart for reading the error — but do not
deep-debug a trace that disagrees with the code on disk either.

## The EMPTY 500 — the API was down, the handler never ran

A 500 with `Content-Type: text/plain`, NO body, answered in ~2–4 ms is
Vite's proxy reporting that it could not reach port 3001 — not an
Express response, so there is no stack trace and no `caution_log` row
for it. nodemon kills and respawns `tsx api/server.ts` on EVERY save
under `api/**` (the 1 s delay plus the boot up to `Server ready on
port 3001`), so while another session — or a formatter — is saving API
files, any request sent in that window fails this way (2026-12-14:
Model Configs' `train-info` returned it while a parallel session saved
`api/services/analysis/**` every few seconds; the same request returned
200 once the API had booted).

Confirm it cheaply: read `netstat -ano | grep LISTENING | grep ':3001 '`
twice a few seconds apart — the owning PID changes across saves — then
wait for the boot and re-send the ORIGINAL request from the page. Only
a 500 with a JSON body or a trace is a handler bug.

The frontend has its own blank-page form: a module that fails to load
or link (a half-saved `data_viz/src/**` file — a syntax error shows
as `[vite] (client) Pre-transform error`, a barrel exporting a name its
sibling lacks leaves an EMPTY `#root` with no overlay and a
`readyState` of `complete`). Read the fresh Vite log for the file;
when it is another session's in-progress file, do not edit it.

## Restart procedure (Windows, Git Bash)

Count the watchers FIRST — there must be ONE `nodemon`:

```
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { \$_.CommandLine -match 'nodemon' -and \$_.Name -ne 'powershell.exe' -and \$_.Name -notmatch 'bash' } | Select-Object ProcessId, ParentProcessId, CreationDate"
```

One `cmd /c nodemon` + its `node …nodemon.js` child (created together) is
the healthy state. A second pair — a leftover `npm run server:dev` — or
a standalone `vite --force` from an earlier restart keeps watching the
same paths:
every save restarts both, they race for the port, the loser logs
`EADDRINUSE` / `app crashed`, and the API is down for both boots
(2026-12-14: the original `concurrently` tree from 22:47 plus a
standalone `npm run server:dev` and `npm run client:dev -- --force`
from 22:49 had been racing all night). Kill every tree you find,
including ones whose launching shell is orphaned — the parent chain
ends in a gone PID, i.e. an earlier agent session, not the user's
terminal.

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
- `[monitor/boot] all … always-on services are up — nothing to start`
  (the count grows with new residents — 26 on 2026-12-14)

Finally, re-send the ORIGINAL failing request from the UI page (browser
tooling — never curl/fetch from the shell, per the dev conventions) and
check the fresh dev log for the new outcome: the Vite stream carries
`Received Response from the Target: 200 <path>` per proxied request,
so `grep -c "Received Response from the Target: [45]"` on the log since
the restart should read 0.
