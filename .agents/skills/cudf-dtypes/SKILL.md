---
name: "cudf-dtypes"
description: "cudf.pandas COMPUTE-LAYOUT preference + dtype rules for this repo. Use BEFORE writing or refactoring ANY dataframe / pandas / numpy / cudf code in builds.*/analysis.* — rolling, groupby, shift/diff, gathers, dtype choices, DB fetch/write paths — and whenever a run logs [cudf fallback] lines or is slow on GPU. Covers the GPU-first layout (whole-frame pandas via shared grouped helpers; host numpy only as a per-group boundary core; NEVER mid-flow hybrids), datetime64 units ([ns]/[us], never [s]/[D]), float64 vs Decimal, NaN-not-nullable, proxy-ndarray unwrapping, and the fallback-log verification workflow."
---

# cuDF-safe dtype selection — what dtype in what scenario

Every `[cudf fallback]` line is one pandas op that failed the cuDF fast path,
dropped to CPU pandas, and paid a GPU↔CPU transfer. The 2026-09 fallback log
studies (aggregated over temp_scripts/*.log) showed **the overwhelming
majority were dtype choices, not missing cuDF features**:

| logged signature | count | root cause |
|---|---|---|
| `ndarray.__getitem__: Unsupported dtype datetime64[s]` | 99,000 | `[s]`-unit date columns (opp_pair runs) |
| `Series.__getitem__: MixedTypeError: Cannot have NaN with mixed` | 13,413 | object-dtype / python-date columns (bond build) |
| `IndexOpsMixin.tolist: cuDF does not support … tolist()` | 9,354 | calling `.tolist()` on proxied GPU columns |
| `Index.__contains__: Forcing slow path (transfer blocking)` | 5,254 | `c in df.columns` / `len(df)` per-op metadata dispatch |
| `DataFrame ctor: Unsupported type <class 'numpy.ndarray'>` | 4,836 | object-dtype ndarrays in dict-of-arrays ctor |
| `pandas.isna/notna: NotImplementedError` | ~8,500 | `pd.isna` on (proxy) ndarrays |
| `astype/getitem/isna: Unsupported dtype datetime64[ns]` | 2,400 | fast-path ops on **proxy-subclass** ndarrays |
| `OpsMixin.__add__: Common type of bool with numeric dtypes …` | 240 | bool×numeric arithmetic |
| `to_numpy: cannot convert to float64 … with missing values` | ~630/run | `to_numpy(dtype=float64)` on null-bearing columns |

The bar (already stated in signals-live-vs-history): **zero `[cudf fallback]`
lines outside the sanctioned boundary helpers.** The scenario table below is
how you get there.

## Compute-layout preference (GPU-first) — fixed 2026-10-02

Established by the roof/floor refactor (bit-identical A/B, bands step
440s → 363s, fallback count 2742 → 2714). Pick the layer BEFORE writing
the compute:

| Layer | Form | Verdict |
|---|---|---|
| Whole-frame pandas | grouped rolling / shift / diff via the shared helpers (`grouped_rolling_agg`, `grouped_shift`, `groupby().diff()`), elementwise `where`-chains on frame columns | GPU — the DEFAULT for every new compute; prefer ONE whole-frame grouped pass over per-group loops |
| Sanctioned host core | ONE per-group numpy block for gather/index algorithms — positional gathers, doubling/sparse tables, row×day 2D grids, PostgreSQL array-literal building; unwrap once via `host_array` at entry, materialize via the REAL DataFrame ctor (`pd.DataFrame._fsproxy_slow`) at exit | host — allowed ONLY where no cuDF-native formulation exists; document the boundary in the module docstring |
| Mid-flow hybrid | `pd.Series(host_ndarray, index=...)`, `Series.take(host_positions)`, host-built masks between GPU ops | BANNED — cudf.pandas 26.08 returns garbage-length Series in this flow (probes: temp_scripts/probe_take.py + dbg_len3.py, 2026-10-02); the ctor class banned in the table below |
| Family-shared calibration classes | base class owns the frame pipeline (population frame in, artifact out), family subclass owns population loading + response/depth wiring; ONE scipy-LS host boundary (design columns unwrapped once via `host_array`) | procedural numpy-vector derivations — positional coefficient vectors, ndarray population math, per-row loops (see the derivation-class section below) |

Hard rules from the same refactor:

- `np.searchsorted(positions, x)` → rank arithmetic on the cumulative
  valid-count prefix: `searchsorted(V, x, 'left') == pref[x]` and
  `searchsorted(V, x, 'right') - 1 == pref[x + 1] - 1` (see
  `ohlc_vector._select_anchor_positions`).
- Scalar-`pd.NaT` setitem infers a **str** column under cudf — init date
  columns with a host `np.full(n, NaT, 'datetime64[ns]')` buffer
  (`ohlc._init_date_columns`).
- Batched writes stay: one REAL concat + one `.loc` write per column
  (B-A3), host arrays in, never proxy objects.
- A dataframe refactor is DONE only when the A/B verification passes:
  identical per-code md5 fold of the output tables
  (temp_scripts/checksum_code.py pattern) AND the `[cudf fallback]`
  count/signature mix does not increase.
- Reference implementations: `analysis/mov_ave_spread/steps/roof_floor_bands.py`
  (whole-frame phases A–C + host event grid D) and
  `analysis/mov_ave_spread/_common/ohlc_vector.py` (host core + rank bounds).
- Compute is organized class-first (see `oxpicious-dev-conventions`):
  a step/derivation is a class holding its params + frames behind a
  `run()`-style method (the `BoostDerivationBase` pattern above);
  pydantic models may carry params/results/config across module
  boundaries but NEVER ride inside frame compute (no per-row model
  objects — row materialization stays at the write boundary).

## Scenario → dtype table

| Scenario | Use | Never |
|---|---|---|
| Date/time read from PostgreSQL | `extract(epoch from col)::float8` in SQL → `epoch_col_to_dt64(df[col], index=df.index)` → `datetime64[us]` | python `date`/`datetime` object columns; `datetime64[s]`; `datetime64[D]` in frames |
| Date column meeting a pandas-native frame (wide ops, rolling corr, host kernels) | `epoch_ns_array(vals)` → raw host `datetime64[ns]` ndarray | mixing units across a merge/concat/isin — cuDF falls back on mixed-unit joins |
| Aligning two date columns (concat / merge / merge_asof / isin) | `to_dt64(x, unit=…)` both sides to the SAME unit | one `[us]` side + one `[ns]` side |
| Any numeric measure (price, ratio, score) | `float64` end-to-end (`::float8` at the SQL source) | SQL NUMERIC → asyncpg `Decimal` objects (poison every downstream op); `float32` (no repo convention needs it; pandas-exact semantics validated on float64) |
| Nulls inside a numeric compute column | `NaN` in a `float64` column | `Int64`/`boolean` nullable dtypes inside cudf frames; int columns that can hold NaN (`cannot convert float NaN to integer`) |
| Flag / indicator column riding a frame | plain `int64` 0/1 (`frame.assign(flag=np.int64(0))`) | nullable `boolean` — `<NA>` masks poison the frame into object dtype |
| Boolean masks in compute | PURE `bool` after filling nulls BEFORE comparing: `ta.fillna(0.0) > 0`, `(rb.fillna(-1.0) == 0) & ta_pos` | comparing nullable `<NA>`-yielding series; then storing the mask back into the frame |
| Bool values in arithmetic (`flag * price`, `mask + 1`) | cast first: `mask.astype("float64")` or `astype("int64")` | direct bool×numeric ops — cuDF raises `Common type of bool with numeric dtypes is not supported` |
| numpy ufuncs / `np.where` / `np.isfinite` on a **Series** | all cuDF-native, verified 2026-10-11 (probe: `temp_scripts/study_cudf_np_ops.py`, 2M rows, zero fallback lines): `np.ceil/floor/abs(s)`, `np.maximum/np.minimum(s, s2)` AND `(s, scalar)`, `np.where(mask, s, 0.0)` in every arg shape (Series, python int, `np.int16`), `np.isfinite(s)`, `-s`, `s.round/fillna/astype/rank(pct=True)`, `s.map(dict)` | none of these — the skill's older np.isfinite warning applies to PROXY NDARRAYS only, not Series |
| Per-row clamp of one column by another | `np.maximum(s, lower)` / `np.minimum(s, upper)` (the verified-native form) | `s.clip(lower=other_series)` — cuDF clip rejects Series bounds ("Length of lower and upper should be equal") and drops to CPU pandas; SCALAR-bounds `.clip(lo, hi)` IS native |
| Nullable ints at the emit/writer boundary only | `astype("Int64")` (or `to_numpy(dtype="object", na_value=None)`) just before row materialization | `Int64` in the long compute frame (Kleene `<NA>` semantics poison grouped ops) |
| Ids / codes (`code`, `sec_type`, `industry_id`) | string columns as groupby/merge/sort keys only (hash ops are cuDF-native) | numeric arithmetic on them (`NumericalColumn * StringColumn`); `series.unique().tolist()` → use `host_unique`; cupy has no str support — unwrap to host numpy first |
| Closed-vocab labels (`regime`, `side`, `action`, `weighting`, `rank_side`, `pool_size`) | the DB column is SMALLINT (its `static.label_dim` code, mirrored by `_common.labels` + `data_viz/api/services/label-codes.ts`); frames carry the int16 code end-to-end, TS decodes at the API boundary (`labelDecodeSql`) | label STRINGS inside any cudf frame — they are the cuDF 26.08 string host-transfer fault class (cudaErrorIllegalAddress after sort/merge/concat); log lines decode via the `*_LABEL` maps |
| Frame-only label passengers (`sec_type` attached per loop, `industry_id` in margins) | attach as int16 frame code (`np.int16(SEC_TYPE_CODE[st])` / `_industry_code_frame` factorize), compute on the code, re-materialize the TEXT at the write boundary from the loop constant or the small code frame (`materialize_sec_type_text` in mov_ave_spread steps) | a constant string column riding a big frame through sort/merge/concat then `host_array` transfer (the `rsi.py` `_host_group_bounds` crash site pre-2026-10-05) |
| Python dates for asyncpg DATE / row dicts | `to_py_dates(df, cols)` or `sanitize_for_db_insert(date_cols=…)` at the FINAL step | object-date columns anywhere upstream — one such column makes every later frame op (even unrelated numeric access) pay MixedTypeError |
| Iteration / membership / dtype probes | `safe_columns`, `column_subset`, `host_dtypes`, `host_isna`, `host_unique`, `host_array` (all in `_common.df_utils`) | `c in df.columns`, `len(df)` in loops, per-column `pd.api.types.is_*_dtype`, `pd.isna(ndarray)`, `.tolist()` on proxied values |

## The datetime64 unit rules (the 99,000-fallback class)

cuDF's fast path supports `[ns]` and `[us]` at frame level; **`[s]` and `[D]`
poison frames**, and proxy-ndarray ops (`astype`, `tolist`, `searchsorted`,
`isna`, `__getitem__`) are effectively **`[ns]`-only**.

- `datetime64[us]` — the DB-READ convention (default of `epoch_col_to_dt64`
  and `to_dt64`): python-datetime resolution, range past the 9999-12-31
  sentinel dates that overflow `[ns]` at 2262. Fine inside frames for
  sort/groupby/merge against other `[us]` columns.
- `datetime64[ns]` — the WIDE-OP convention (`epoch_ns_array`): matches
  pandas-native Timestamps so cudf merge/isin/concat against ns frames hits
  the GPU hash path, and the only unit with a proxy fast path.
- `datetime64[s]` — never. Feeding python datetime objects into the frame
  ctor produced `[s]` under cudf.pandas' auto-convert while host pandas
  produced `[ns]` — "a backend-dependent accident" per the
  `epoch_col_to_dt64` study; one `[s]` column = every downstream ndarray
  op falls back. Read dates as epoch `::float8` and convert explicitly.
- `datetime64[D]` — never inside a frame (`__setitem__` ValueError). `[D]`
  exists only as the terminal host-side cast when materializing python
  `date` objects (`to_py_dates`, `sanitize_for_db_insert` date_cols branch).
- Epoch math always on RAW host numpy: seconds float64 →
  `astype("datetime64[s]")` → up/down-cast to the target unit (exact; numpy
  reads the integer as a count of the TARGET unit, so a direct
  `astype("datetime64[us]")` would misread seconds as microseconds).
- `.dt.date` is not implemented by cuDF (per-element fallbacks) — use
  `to_py_dates` or `.dt.floor("D")` on host arrays.

## The proxy-ndarray discipline (the "transfer is blocked" class)

`series.to_numpy()` / `.values` under cudf.pandas return a **proxy-subclass
ndarray**: every downstream numpy op dispatches through the cudf fast/slow
machinery (profiling showed 128 of 136 s per long-history code burned there)
and non-`[ns]` datetime units raise `Unsupported dtype` on it.

- Unwrap ONCE at the pandas→numpy boundary: `host_array(x)` — then
  everything downstream is plain host numpy, any dtype, zero dispatch.
- Never feed proxy arrays into the `pd.DataFrame(dict)` ctor — that is the
  `Unsupported type <class 'numpy.ndarray'>` / ctor-`datetime64[ns]` storm.
- `pd.isna(arr)` has no fast path for ndarrays at all → `host_isna(arr)`
  (branches on `arr.dtype.kind`: `np.isnan` / `np.isnat` / all-False for
  int-bool / `x != x` for object).
- Metadata (`df.columns`, `df.dtypes`) is one explicit transfer via
  `np.asarray` — `safe_columns` / `host_dtypes`; then branch on `.kind`
  host-pure instead of per-column `pd.api.types.*` probes.

## NaN / null semantics in compute

- Keep NaN in float64 columns through all compute; `where()`/masking
  preserves it; cuDF grouped rolling honors NaN exclusion natively.
- Fill BEFORE comparing when you need a pure-boolean mask
  (`fillna(0.0)`, `fillna(-1.0)` sentinels) — comparisons on nullable
  dtypes yield `<NA>` and poison the frame.
- `to_numpy(dtype=np.float64, na_value=np.nan)` — without `na_value` a
  null-bearing column raises per call (~630 fallbacks per stock-scale run).
- For asyncpg bulk writes: ints must stay python ints
  (`to_numpy(dtype="object", na_value=None)` — never float64-coerce; asyncpg
  encodes by value and would send float8 for integer DB columns). All of
  this is already inside `sanitize_for_db_insert` — call it, don't re-roll.
- NaN-containing EMA inputs: `compute_emas` falls back to pandas on purpose
  (the discounted-sum CUDA kernel would propagate NaN) — pre-clean or accept
  the logged fallback.

## Family-shared calibration classes (the derivation pattern)

Established 2026-10-11 by the ohlcv-boost derivation
(`analysis_signals/engines/ohlcv_boost/_calib.py` +
`boll_std/_derive.py`) — the pattern for family-varying calibration
code, verified bit-identical against its numpy-vector predecessor
with zero fallback lines:

- **Class-based + inheritance over if/else**: `BoostDerivationBase`
  owns the family-agnostic pipeline (frames in → measured ladders →
  bounded trust fit → per-year-sign axis retention → K → ship gates →
  artifact out); each family subclass owns ONLY its population loader,
  response/depth wiring and bucket identity. A new family's derivation
  = a new subclass, never a branch in shared code.
- **Pandas frames end-to-end**: ONE population frame whose column
  vocabulary the base owns (`y_bp` the response, `*_code` the day-0
  axes, `depth_z`, `eo/ev/er` the applied edges, `score`); ladders =
  `groupby().agg(["mean","size"])` + evidence floors; per-year slopes
  = groupby cov/var identities (assign the `_x/_y/_xy/_x2` product
  columns, then ONE grouped sum pass — never per-row or per-group
  python loops); K = `Series.quantile`; weights/gates = column
  arithmetic + `clip`. Loops only over structural iterables (sides,
  years, bootstrap replications).
- **Coefficients travel as NAMED dicts** (`{"beta_ohlc", "beta_vol",
  "beta_rsi", "gamma"}`) — positional coefficient vectors are a
  real off-by-one bug class (the first derivation scored with the
  intercept as β_ohlc; nothing downstream caught it until the gates
  saw an all-zero score).
- **ONE host-numpy boundary per fit**: `scipy.optimize.lsq_linear` +
  its month-cluster bootstrap unwrap the design columns once via
  `host_array` and stay numpy-side (column_stack / argsort /
  percentile inside the boundary only) — the `engines/_curve_fit`
  precedent extended to calibration code.
- **cudf-safe details**: month keys as `dt.year * 12 + dt.month`
  (NEVER `.dt.to_period` — per-element fallbacks); bool×numeric still
  banned inside accumulators (init as `col * 0.0`, never
  `notna() * 0.0`; cast `notna().astype("float64")` before weighting).
- **DB-boundary date rule (bit us 2026-10-11)**: epoch-extracting SQL
  frames convert epoch→datetime64 AT the frame boundary
  (`pd.to_datetime(arr * 1e9)`); joining a raw-date frame against an
  epoch-float frame silently matches NOTHING (all axis rows missed →
  ladders empty → the fit pinned β at 0 — a plausible-looking wrong
  answer, not an error). Also: `mov_ave_price_vs_amt` stores
  vol_state/px_speed SMALLINT codes DIRECTLY — label-map only TEXT
  stores (`ohlc_gaps.pattern`); mapping ints through the label dict
  silently NaNs the whole axis.
- **Verify IN-PIPELINE, not standalone**: the same derivation logged
  0 fallbacks standalone and 62 inside the signals pipeline — the
  engine imports initialize `numba.cuda`, after which cudf's udf
  `.map` path fails to compile ("user defined function compilation
  failed"). Two resulting rules: `Series.map(callable)` on a string
  column is a numba state lottery — parse python-string grammars
  HOST-side (`host_array` + a list comprehension over the small
  frame); label→code on string columns goes through a MERGE with a
  tiny lookup frame (cuDF-native hash join), never `.map(dict)` when
  the engine may have touched numba.
- **A derivation refactor is DONE when** the regenerated config
  artifact is bit-identical (values + gate outcomes) AND the
  IN-PIPELINE run logs zero `[cudf fallback]` lines.

## numba kernel shelf (landed 2026-12-02) — the rules when adding one

The shelf lives in `_common/df_utils/kernels/numba_*.py`
(`numba_rolling_quantile` — grouped rolling quantile + rank(pct) via an
incremental sorted-window kernel, behind `rolling.py`'s
`grouped_rolling_quantile` / `grouped_rolling_rank_pct`;
`numba_expanding` — grouped expanding mean/std, CPU-njit only). Both
are disk-cached (`NUMBA_CACHE_DIR` → `<repo>/.cache/numba`, gitignored;
keyed by source hash + toolchain + compute capability for CUDA — a
conda upgrade invalidates cleanly), registered for the startup prewarm,
and wired by `bootstrap_runtime` (it imports the kernel modules between
`activate()` and `NumbaCache.prewarm()` — registrations must precede
the warm pass; importing numba there is safe, CUDA context init is
what must stay after activate).

Rules for a new kernel:

- declare `@cached_cuda_jit` / `@cached_njit` (never bare `@njit` /
  `@cuda.jit` — the `_common.numba_cache` wrappers force `cache=True`);
- register a zero-arg warm callable with `NumbaCache.register(desc,
  lambda: kernel(...))` right after the definition (guarded by
  `cuda_is_available()` for CUDA entries — GPU exists only under
  Linux/WSL);
- never `import numba` before bootstrap has pinned `NUMBA_CACHE_DIR`;
- **THE FMA RULE (2026-12-02 probes)**: numba's CUDA target compiles
  NVVM with fmad=true — `a + b*c` silently becomes one-rounding FMA
  and shifts results 1 ulp vs the CPU twin / pandas (81-row drift on
  the quantile probe). So CUDA kernels perform NO float arithmetic:
  they emit RAW quantities (order statistics, integer counts) and the
  pandas float formulas are assembled HOST-side in numpy
  (`np.where`-SELECT — an always-evaluated expression would flip
  -0.0). Recursive float chains (expanding Kahan/Welford) can't be
  split → those kernels are CPU-NJIT only (njit LLVM with fastmath off
  does not contract, verified bit-identical).
- **bit-parity is per-pandas-internals, not per-numpy-docs**: pandas
  3.0.3's `roll_mean` outputs the Kahan high part `s/nobs` WITHOUT the
  compensation, with a uniform-value special case (`consec >= nobs` →
  `prev`) and all-same-sign clamps (`neg_ct` via signbit); `add_var`
  is Welford with a KAHAN-COMPENSATED mean (`prev_mean = m - comp`) —
  the plain-Welford form drifted 122 rows. Source of record: pandas
  `_libs/window/aggregations.pyx` (archived at
  `temp_scripts/ref/aggregations.pyx`).
- rolling order statistics over grouped frames: use the sorted-window
  incremental algorithm (binary-search insert/remove per slide) — the
  naive per-row window rescan lost ~16x to pandas' incremental
  skiplist at w=1260 on the 848k-row full-universe probe.
- dispatch through the existing helpers (`rolling.py`) with a small
  module MIN_ROWS gate + try/except one-shot-logged pandas fallback —
  call sites never branch on the backend themselves. Note pandas'
  GROUPED rolling `rank(center=True)` is boundary-contaminated (shifts
  results across groups; pct > 1.0 observed) — the kernel refuses it
  (dead path: zero call sites).
- the numba-state lottery above applies unchanged — numba.cuda init
  still breaks cudf udf `.map` compilation, which is why `prewarm()`
  runs AFTER `activate()`, not before.
- **`NumbaCache.prewarm()` is INCREMENTAL (2026-12-14)**: warmed
  descriptions are tracked and `register` is deduped by description, so
  a DOMAIN entry point imports its own kernel module after
  `bootstrap_runtime()` and calls `NumbaCache.prewarm()` again — only the
  newly registered kernels compile/load (the strategy trainer warms 7 in
  0.1 s from disk; cold compile is ~5 s). A kernel module registers its
  warm callables at import, as the shelf does.
- **A `prange` body must be its own `@cached_njit` helper** when it needs
  per-iteration allocated state: a conditionally-allocated buffer inside
  the parallel loop fails to compile (`AssertionError: unexpected cycle in
  lookup()` from the parfor reduction pass).
- **BIT-PARITY TRAPS when a kernel replaces pandas / Python code**
  (each one failed a run on the way to the trainer's kernels,
  `strategy/factors_and_algos/_kernel/numba_kernels.py`; keep the
  reference and verify bytes, not rounded numbers):
  1. divide — `a / b` is NOT `a * (1 / b)` (one ulp);
  2. **Python 3.12's builtin `sum()` over floats is Neumaier-compensated**
     — a kernel's running `+=` is one ulp off it on MOST lists (17,301 of
     20,000 random ones), enough to flip a 4-dp rounding; replicate it
     (`numba_kernels._sum_step` / `_sum_close`), and keep the Python side
     on `sum()` over the SAME element order;
  3. a derived series may read a STORED (rounded) value rather than the
     raw one the producing loop used (the engine's daily rows normalize
     on the first BUY's 6-dp stored fill);
  4. a carried-state reduction (state entering each block from the last)
     has NO bit-exact per-block shortcut — "exact in real arithmetic" is
     not exact; replay the loop op-for-op (still 1,000× faster than
     NumPy at 400 trials × 12,870 splits).
- **CUDA kernels MAY hold float add / subtract / compare / divide chains**
  — the FMA rule bars MULTIPLICATION feeding an add (the only thing NVVM's
  `fmad=true` contracts); division keeps NVVM's default IEEE `prec-div`.
  The bar for such a kernel: its output verified bit-identical to the
  `@cached_njit` CPU twin AND to the Python reference (the CSCV span
  Calmar: 5,148,000 values, 0 differing). `math.pow` is NOT libm's `pow`
  on the device — keep anything feeding a rounding-sensitive decision
  (a CI bound) on the CPU.
- a CUDA kernel cannot call an `@njit` helper — compile ONE plain
  implementation twice, `cached_njit(inline="always")(impl)` for the CPU
  and `cuda.jit(device=True, inline="always")(impl)` for the device (the
  shelf's `_lower_bound_impl` pattern).
- `@cached_njit(parallel=True)` costs ~0.1–0.2 ms of thread wake-up per
  call even for tiny inputs (24 threads): fine at the 0.3 ms/eval the
  trainer pays, but do not wrap sub-100-microsecond work in `prange`.

## Misdiagnosis guard — these are NOT dtype problems

cudf.pandas legitimately lacks some ops; no dtype choice fixes them. Route
per the gpu-df-compute playbook (`_dev_agent/skills/gpu-df-compute/SKILL.md`):
`rolling().corr()/cov()` → `pairwise_rolling_corr` (CuPy kernel); FFT →
`cupyx.scipy.fft`; `ewm(adjust=True)` → pandas path; `merge(indicator=True)`;
`GroupBy.apply` with kwargs. Also expect (sanctioned) fallback lines inside
the boundary helpers themselves (`to_py_dates`, `sanitize_for_db_insert`,
`dates_to_python`, `value_points`, `frame_records`, `csv_copy` rendering).

## Verifying a change

1. `activate()` enables the fallback logger by default (`LOG_FAST_FALLBACK=1`);
   export `CUDF_FALLBACK_TRACE=1` to append `@ file:line` caller locations.
2. Run the task (WSL conda, `--sec-type index` scope first; `etf` if margin).
3. Grep the captured stdout: `grep "\[cudf fallback\]" <log>` — investigate
   every line outside the sanctioned helpers; recurring signatures mean a
   dtype contract breach upstream (find the column:
   `df.dtypes` via `host_dtypes`, look for `object`, `datetime64[s]/[D]`,
   `Int64`, `boolean`).
4. A frame that is clean at construction usually stays clean: enforce dtypes
   at the fetch boundary (`::float8` + `epoch_col_to_dt64`) rather than
   patching ops downstream.

## Re-validated live on cuDF 26.08 (2026-09-27 probes + builds.bond run)

Still falls back (fix these): `pd.to_datetime(errors="coerce")` on a Series
(use the try-clean-parse/except-coerce idiom — see pboc_omo.py, sse
`__main__.py`); `Series.tolist()` on proxied values (use `host_array` first);
`astype(int)` on NaN-bearing floats; `c in df.columns` per check
(`column_subset`); `read_csv(encoding=…)` (cudf lacks the kwarg — the host
fallback on tiny CSVs is the sanctioned small-data route); scalar
`Timestamp.date()` in log lines.

No longer falls back (historical signatures above are version-stale — do
NOT churn working code over them): `to_numpy(dtype=float64)` on NaN-bearing
columns; `pd.to_numeric(errors="coerce")`; `Series.map(dict)`;
`to_dict(orient="records")`; isin/merge/compare across mixed datetime64
units ([ns] vs [s]/[us]) — correct results, zero fallback lines; `[D]`
array setitem + groupby; nullable `Int64` columns in merges (only dtype
printing falls back). The old "mixed-unit ops fall back" rule remains the
alignment convention for NEW code (`to_dt64`) but is not a live error class.

## Run scope — all indices for development, the 10 named indices for TEST only (MANDATORY)

Short form of the "Run scope" section in `oxpicious-dev-conventions`
(that skill is authoritative; user-directed 2026-11-29). Development /
nightly = ALL indices (and industries; etf and stocks only when
explicitly said): every pipeline builds the sec_type's full universe by
default. The 10 named indices (000001, 931743, 931160, 931071, 000015,
930708, 931994, 931594, 000683, 000991) are the TEST scope only —
`--codes test`, test runs only, never a nightly / orchestrated scope.
The scope is ALWAYS a passed argument (`_common.code_scope.CodeScope`:
no `--codes` = all, `--codes test`, or explicit codes) — never hardcoded
to UI, py or sql (no code list in a pipeline / config / SQL view /
check / tier file / page).
