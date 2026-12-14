---
name: vram-chunking
description: "How to size and CHUNK source data so a pipeline's GPU working set fits free VRAM in this repo (8 GiB pre-check gate since 2026-12-07). Use BEFORE writing ANY compute whose working set scales with the universe — wide cross-sectional (T, N, N) tensors, cross-pair / cross-pool passes, full-universe wide merges, corr matrices — or whenever a GPU run dies on CuPy/cuda MemoryError, OOMs mid-pipeline, or silently drops to the numpy kernel because full-width blocks exceed VRAM. Covers: deriving chunk sizes DYNAMICALLY from free VRAM (never hardcoded), the live-intermediate sizing model (linear vs N² scaling), the two in-repo chunking patterns (free-VRAM tensor-fit and semantic work-unit budget), the MemoryError halving-retry loop, per-chunk del + gc discipline, host accumulators, and the bit-identical A/B verification bar."
---

# VRAM-fit chunking — size the working set from free VRAM, then chunk to fit

The card is 8 GiB of USABLE headroom for a pipeline (the `pre_check` gate
was lowered 16 → 8 GiB, user-directed 2026-12-07), and it is SHARED: the
local-model host keeps Jev / OCR models resident for 600 s after their
last use, and other GPU pipelines take and release tens of GiB (free VRAM
swung 15.6 → 30.2 GiB within minutes, 2026-11-29). A chunk size or block
width that was sized once — in config, at write time, against a 16 GiB
assumption — is wrong half the day. The rule:

**Measure free VRAM at RUN TIME, derive the chunk size from it, and if
the whole working set does not fit, chunk the source data so every GPU
op stays resident. The card does not grow; the working set shrinks.**

## The memory landscape (read first)

- `MIN_GPU_FREE_GB = 8.0` in `_common/pre_check.py` — every
  analysis/build entry point refuses to start below 8 GiB free
  (nvidia-smi device-wide, best device). Exit 11 = VRAM-short (the
  orchestration runner asks the model host to offload and retries at
  once); exit 12 = RAM-short (queued, 10-min retry).
  `ANALYZE_MIN_GPU_GB` is the sanctioned env override for running a
  module concurrently with a GPU-resident module.
- Default allocator is `cudaMallocAsync` (the cudf.pandas install-time
  RMM pool is disabled unless `OXPICIOUS_RMM_POOL=1` — the
  `gpu_residual_memory_study` decision), so VRAM usage tracks LIVE
  computation and returns to the card at process exit.
- The op-level router (`_common.df_utils.should_use_gpu` /
  `decide_gpu`) does breakeven + availability ONLY — there is NO VRAM
  fit check in the routing path ("cudf.pandas manages GPU memory
  internally"). Fit is each pipeline's own responsibility: a working
  set over free VRAM either OOMs or silently falls back to the slow
  numpy/pandas kernel.
- The cudf.pandas hook reserves the CUDA context (~1.6 GiB) for the
  process lifetime even when every op falls back — another reason the
  75%-cap budget below leaves headroom instead of sizing to 100%.

## Probe free VRAM — in-pipeline, at compute time

```py
import cupy as cp
free_bytes, _total = cp.cuda.runtime.memGetInfo()   # (free, total), bytes
```

This is the sanctioned in-pipeline probe (`builds/cross_stats/
compute/_gpu_corr.py::_fit_block_and_chunk`). Guard it with
try/except and degrade to the CPU path when cupy is unavailable (no
GPU = host RAM, no VRAM cap). Device-wide alternatives exist for other
layers — nvidia-smi in `pre_check`/`post_check`/`_detector`, torch
`mem_get_info` in the model host's `VramProbe` — but INSIDE a pipeline,
probe with cupy: it sees what THIS process can actually allocate.

## The sizing model — count the LIVE intermediates

Estimate the chunk's peak VRAM as: every full-size tensor alive at the
same time × its dtype bytes × its dimension product, then apply the
cap. Never eyeball "N rows is fine".

- **Scaling law decides the chunk axis.** Linear-in-N working sets
  chunk on ROWS (or subjects, or pairs). Quadratic working sets — the
  (T, N, N) pairwise-corr tensor family — chunk on COLUMNS: peak
  scales as T × N² where N = subjects + benchmarks in the block, so
  every subject column interacts with ALL columns and the cross term
  dominates (the former subject-only block size ignored N² and
  OOM-fell-back at full width; chunking the BENCHMARK axis restored
  GPU residency at unchanged float64 parity).
- **Degrade to the host kernel as the escape, not as the plan.** If
  the derived chunk size collapses to degenerate (chunk <= 1), raise —
  or fall back to the numpy backend (host RAM, no VRAM cap) the way
  `_gpu_corr` does with `_CPU_SUBJECT_BLOCK`.

Shared helpers (import, don't re-roll) — `_common/df_utils/_thresholds.py`:

- `estimate_df_memory_bytes(n_rows, n_numeric_cols)` — 8 B/cell × 3
  (the 3× covers cuDF internal buffers + rolling/groupby workspaces).
- `fits_in_vram(n_rows, n_numeric_cols, vram_free_bytes)` — against
  `VRAM_USAGE_CAP = 0.75` of free VRAM. The 0.75 cap is the house
  constant: headroom for the CUDA context, cuDF intermediates, and the
  model host's tenants. Reuse it for custom sizing models too
  (`budget = 0.75 * free_bytes`).

## Pattern 1 — free-VRAM tensor fit (wide kernels, N² working sets)

`builds/cross_stats/compute/_gpu_corr.py::_fit_block_and_chunk` is the
reference. The working set is `_TENSOR_LIVE_COUNT` (≈8: xm, ym, sx, sy,
sxx, syy, sxy, masks) (T, N, N) float64 tensors; N = subject_block +
bench_chunk:

```py
budget = 0.75 * free_bytes                      # VRAM_USAGE_CAP
per_cell = _TENSOR_LIVE_COUNT * 8.0 * max(t_len, 1)   # bytes per N² cell
n_max = int(math.sqrt(max(budget, 1.0) / per_cell))   # N² scaling → sqrt
block = min(_MAX_SUBJECT_BLOCK, max(_MIN_SUBJECT_BLOCK, n_max - n_bench))
chunk = min(n_bench, max(1, n_max - block))
```

Then loop subjects in blocks × benchmarks in chunks, scattering each
chunk's tensor cells into HOST accumulators (`np.full(n, np.nan)` per
output frame, assigned back to the frame once per window — one host
assignment, never per-chunk GPU setitem), and `del tensor` per chunk.

## Pattern 2 — semantic work-unit budget (per-group pipelines)

`analysis/market_crowdedness/compute/driver.py` is the reference for
pipelines whose compute is naturally per-group (pool, code, pair):

```py
CHUNK_PAIR_BUDGET = 8_000   # membership pairs per chunk (config.py)
```

- Walk cumulative group sizes and CUT where the accumulated work-unit
  count crosses the budget — cuts map to contiguous `.iloc[a:b]` row
  ranges of the members frame.
- **A chunk NEVER splits a semantic group** (a pool, a code, a pair).
  Every pillar is per-(sec_type, pool) and a chunk never splits a pool,
  so the concatenated output is bit-identical to the unchunked pass.
  This is what makes chunking SAFE: chunk boundaries ride group edges.
- Per chunk: `del` every chunk-local frame, `gc.collect()`, log the
  chunk's progress (`chunk k/N: pairs a..b -> X rows`), append parts to
  lists; ONE `pd.concat` at the end builds each output frame.

## The MemoryError halving-retry loop — while, never for-range

When a chunk still OOMs at run time (another tenant grabbed VRAM
between probes), halve the chunk and RETRY FROM THE CURRENT OFFSET:

```py
c0 = 0
while c0 < n_chunks_total:
    c1 = min(c0 + chunk, total)
    ...
    while True:
        try:
            tensor = compute(chunk_slice)
            break
        except MemoryError:
            if chunk <= 1:
                raise
            chunk = max(chunk // 2, 1)
            c1 = min(c0 + chunk, total)   # re-derive, same c0
```

A `for` loop with a fixed step would leave UNCOMPUTED GAPS when `chunk`
shrinks mid-pass (the retry must restart at the current `c0` with the
new size). Advance `c0` only AFTER the chunk's outputs are scattered.

## Chunking smaller pandas/cudf frames (the general recipe)

For ordinary whole-frame compute that grew too big for 8 GiB:

1. **Fetch per chunk at the source.** The natural chunk in most
   pipelines is the per-code loop (one code's history at a time) —
   keep it; the frame that must NOT grow is a CROSS-sectional one
   (all codes in one frame). If a single code's history is itself too
   big, chunk by DATE WINDOW and carry state across chunks explicitly
   (seed windows with the previous chunk's tail rows for rolling
   warmup — a rolling window needs its lookback rows present, so
   overlap windows by the window length and drop the warmup rows from
   each chunk's emit).
2. **Size the chunk from free VRAM** with the sizing model above
   (count intermediates; `estimate_df_memory_bytes` for the frame
   itself), not from a hardcoded row count.
3. **Emit per chunk, hold nothing GPU-side across chunks** — outputs
   go to host accumulators / part lists; `del` + `gc.collect()`.
4. **Concat parts once**; keep dtypes identical across chunks (a
   part-list concat with mixed dtypes silently upcasts).
5. **Verify the A/B bar** (the `cudf-dtypes` rule): per-code md5 of
   the output tables identical to the unchunked reference AND no new
   `[cudf fallback]` signatures. Chunking that changes output is a bug,
   not an optimization — chunk along group edges so it cannot.
6. **Log the sizing decision** (`VRAM-fit sizing: block=…, chunk=… —
   full-width exceeds free VRAM`) so the next reader knows chunking is
   active and why.

## When NOT to chunk

- Per-code pipelines whose frames are one code's history — already the
  natural chunk; the universe scaling lives in the loop, not the frame.
- Frames under the breakeven thresholds (`_thresholds.breakeven_rows`)
  — they run CPU-side anyway; chunking adds complexity for nothing.
- Host-RAM problems (DB fetch batching, `_batched_copy` write batches)
  are a different constraint — chunk those by the DB write/fetch
  conventions, not this skill.
