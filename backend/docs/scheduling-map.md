# Scheduling subsystem — live/dead code map

> Prompt 15 (Phase 6a), §5. This is the map that makes Commit D's dead-code removal
> reviewable and revertible in isolation. Every line number was checked against the
> checkout at Commit B (`7640c9e`); nothing here is assumed.

## TL;DR

`scheduling/utils.py` is **1694 lines**, of which **~530 lines (31%) are dead string
literals**: five `WorkerProcess` methods that moved to `scheduling/utils_mixin.py` during
the Cython migration, plus a dead `__slots__` block and two dead import blocks. They never
execute — a `""" ... """` at class level is an expression statement, evaluated and discarded
at import time, and it defines nothing. The live implementations are in the mixin, reached
through the MRO. **Commit D deletes the dead blocks; no live code changes.**

They are easy to miss because `ast` (and anything that imports the module) sees only the
live methods, while `grep` sees the dead `def` lines too — the dead code is text inside a
string.

---

## 1. Method resolution — the MRO proof

`WorkerProcess` is declared `class WorkerProcess(mp.Process, WorkerProcessMixIn)`
(`utils.py:82`; the mixin is imported at `utils.py:80`). `mp.Process` does not define the
five scheduling methods, so Python resolves them through the MRO to `WorkerProcessMixIn`:

```text
WorkerProcess.__mro__ =
    scheduling.utils.WorkerProcess
  → multiprocessing.context.Process
  → multiprocessing.process.BaseProcess
  → scheduling.utils_mixin.WorkerProcessMixIn
  → builtins.object
```

The five moved methods are **absent from `WorkerProcess.__dict__`** and resolve to the
mixin. Verified by introspecting the live import (not the string literals):

| method | `__module__` | `__qualname__` | in `WorkerProcess.__dict__`? |
|---|---|---|---|
| `process_step` | `scheduling.utils_mixin` | `WorkerProcessMixIn.process_step` | **False** |
| `check_resource_availability` | `scheduling.utils_mixin` | `WorkerProcessMixIn.check_resource_availability` | **False** |
| `check_chain_availability` | `scheduling.utils_mixin` | `WorkerProcessMixIn.check_chain_availability` | **False** |
| `check_dependencies` | `scheduling.utils_mixin` | `WorkerProcessMixIn.check_dependencies` | **False** |
| `schedule_interval_for_step` | `scheduling.utils_mixin` | `WorkerProcessMixIn.schedule_interval_for_step` | **False** |

Control — `process_runsheets` was *not* moved and stays on `WorkerProcess`:

| method | `__module__` | in `WorkerProcess.__dict__`? |
|---|---|---|
| `process_runsheets` | `scheduling.utils` | **True** |

### Why tooling misses the dead code

`grep -nE '^    def ' scheduling/utils.py` reports `def process_step` at **1094**,
`def check_resource_availability` at **1307**, `def check_chain_availability` at **1352**,
`def check_dependencies` at **1458**, `def schedule_interval_for_step` at **1549** — but
those lines are *inside* `""" ... """` literals. `ast.parse` never yields them as methods.
Refactor tools, linters, and IDEs that use the AST (or import the module) see only the live
methods; the dead copies survive only as text. That is exactly why they rotted unnoticed.

---

## 2. Dead blocks → live replacements

Each dead block in `utils.py` is a pre-Cython duplicate of a method that now lives in
`utils_mixin.py` as a **public→private Cython pair**: a thin `@ct.ccall` wrapper that
delegates to a `@ct.cfunc` implementation.

| dead block (utils.py) | dead `def` line | live replacement (utils_mixin.py) |
|---|---|---|
| `process_step` | 1094 | `process_step` (41) → `_process_step` (47) |
| `check_resource_availability` | 1307 | `check_resource_availability` (267) → `_check_resource_availability` (272) |
| `check_chain_availability` | 1352 | `check_chain_availability` (315) → `_check_chain_availability` (320) |
| `check_dependencies` | 1458 | `check_dependencies` (432) → `_check_dependencies` (437) |
| `schedule_interval_for_step` | 1549 | `schedule_interval_for_step` (575) → `_schedule_interval_for_step` (580) |

### 2.1 `process_step` — live-side behavioural differences

- **C13 off-by-one (live side, already logged).** Live slices
  `all_steps_np[step_index + 1 : last_step_in_sheet]` (`utils_mixin.py:229, 256`), which
  **excludes** the sheet's final step. The dead copy sliced
  `.iloc[start : last_step_in_sheet + 1]`, which **included** it. This is defect **C13**,
  already documented at `00-CONTEXT.md:265`; the live behaviour is what ships.
- **`strict_prioritization` branch.** Live has it (`utils_mixin.py:218-219, 249-250`); the
  dead copy always used the sheet's last step index.
- Iteration: dead `enumerate(self.all_steps.values)` → live `np.arange(len(...))` +
  `all_steps_np[i]`. Pure pandas→numpy, no semantic change.
- Timer placement: dead timed the whole method; live times per step. Instrumentation only.

### 2.2 `check_resource_availability` — no logic difference

Both are numpy-based; only annotations changed (`bool`/`int` → `ct.bint`/`ct.int`). Clean.

### 2.3 `check_chain_availability` — no logic difference

pandas `.iterrows()` / `chain_step['col']` → numpy `np.arange` /
`chain_step[self.step_columns.index('col')]`. Both carry the same no-op `chain_index += 1`.

**Prompt 26 (phase 8f) update:** the live side no longer matches the dead block it replaced -
the load matrix is read, never copied, and the copy-and-write machinery is gone (§9).

### 2.4 `check_dependencies` — live-side behavioural differences

- **No-first-step fallback.** Live returns `False` when the resource has no first step
  (`utils_mixin.py:480-482`); the dead copy fell through to the rest of the body
  (`utils.py:1492-1500`). The live `return False` is what ships.
- **`strict_prioritization` branch.** Live has it (`utils_mixin.py:473-474`); dead does not.
- The dead `else` branch has a no-op `previous_steps[::-1]` (`utils.py:1518`) — a reversal
  computed and thrown away. Live does not have it.
- pandas `.iat` / `.iloc` → numpy. Mechanical.

### 2.5 `schedule_interval_for_step` — no logic difference

pandas `.iat` → numpy `all_steps_np`. Mechanical. **Note:** the
`tool_load_np[interval_index][index] = True` write exists in *both* copies (dead
`utils.py:1583`, live `utils_mixin.py:620`). Under pandas 3.x Copy-on-Write that array is
read-only and the assignment raises `ValueError` — a separate runtime defect, **not** fixed
here (scheduler-core work is prompt 16).

---

## 3. Dead blocks that are *not* method duplicates

| dead block (utils.py) | lines | what it is |
|---|---|---|
| typeguard import | 22 | `#from typeguard import typechecked` — commented out |
| line_profiler + `profile` | 26-36 | string block; defines `profiler` and a `profile` decorator nothing uses |
| cython imports | 38-44 | string block; the *live* cython usage is in `utils_mixin.py`, not here |
| `__slots__` | 84-93 | string block; its own comment: "__slots__ does not work with cython mixin for some reason" |

Scattered dead comments (verified by grep). Commit D removes the string blocks — and the
`#@typechecked`/`#@profile` markers *inside* them (1092, 1093, 1306, 1351, 1457, 1548) —
but deliberately leaves these standalone one-liners, which are harmless and sit directly
beside live code (removing them adds review noise and edit risk for no behavioural gain):

- commented-out typeguard calls in `__init__`: **165, 167**.
- commented-out `#@typechecked` decorators above live methods: **359, 609, 641, 799, 863, 1285, 1619, 1656, 1679**.
- commented-out `profiler.print_stats()` inside live `_run_scheduling`: **581**.
- `#pd.set_option('use_inf_as_na', True)`: **73**.
- `#from resources.serializers import ...`: **48**.

`utils_mixin.py` also carries a small dead string block (**6-15**, a duplicate `profile`
helper) — left in place; Commit D is scoped to `utils.py` only.

---

## 4. Live `WorkerProcess` methods (utils.py) — for completeness

`__init__` (148), `obtain_timezone` (170), `read_schedule_settings` (201), `shutdown` (283),
`run` (301), `run_scheduling` (324), `log_run_skipped_by_lock` (346), `_run_scheduling`
(360), `create_intervals` (610), `process_resources` (642), `process_resource_availability`
(800), `process_runsheets` (864), `process_strict_prioritization` (1286),
`get_category_tree` (1620), `get_qualified_resources` (1657), `convert_weekdays` (1680).

Note `process_strict_prioritization` (1286) is sandwiched between the dead `process_step`
(1091-1283) and dead `check_resource_availability` (1305-1348) blocks — removal must not
touch it.

---

## 5. typeguard / profiler / cython — dependency status

| library | pinned? | live usage? | verdict |
|---|---|---|---|
| **typeguard** | **no** | none — only a commented-out import (utils.py:22, utils_mixin.py:4) + `#@typechecked` comments | **dead** |
| **line_profiler** | **no** | none — only inside dead string blocks (utils.py:26-36, utils_mixin.py:6-15) | **dead** |
| **cython** | **yes** (`cython==3.3.2`, requirements.txt:11) | yes — `utils_mixin.py:17` `import cython as ct`; `@ct.cclass`/`@ct.ccall`/`@ct.cfunc`; `ct.int`/`ct.bint`/`ct.void`/`ct.float` | **live, required** |

**typeguard is dead, not a dependency.** It is in neither `requirements.txt` nor
`requirements-dev.txt`, and nothing imports it. Every `@typechecked` decorator and call is
commented out.

**cython is a real, pinned dependency.** `utils_mixin.py` imports it at module level (line
17) and uses it for the class decorator and type annotations. The `if ct.compiled:` guard
(utils_mixin.py:19-21) falls back to plain `numpy`/`datetime` when the module is *not*
compiled, so the code imports and runs as ordinary Python with cython merely installed. The
`ct.*` import block inside `utils.py` (38-44) is a dead string-literal duplicate; all live
cython usage is in the mixin.

**Prompt 26 (phase 8f):** this environment runs the mixin as **interpreted Python**
(`cython.compiled = False`, verified 2026-12-18); the §9 benchmark numbers describe that
regime only. The chain path now reads `tool_load_np`/`operator_load_np` directly - there is
no `copy()` left anywhere in `utils_mixin.py`.

---

## 6. Notes for prompt 16 (scheduler core) / 17

- **C13** (process_step off-by-one) is a **live-side** defect, logged at
  `00-CONTEXT.md:265`. Do not "fix" it by copying the dead block's behaviour.
- **pandas 3.x Copy-on-Write** breaks three writes in the live scheduler path:
  `utils.py:933-938` (in-place `.values[:] =`), `utils.py:1005-1006`
  (`.replace({...}, inplace=True)`, a silent no-op under CoW), `utils_mixin.py:620`
  (`tool_load_np[...] = True`). The scheduler has never run against the pinned pandas
  3.1.2. Scheduler-core defects for prompt 16; out of scope here.
- The `check_dependencies` no-first-step `return False` (live) vs fall-through (dead) is a
  behavioural choice the live code made deliberately; preserve it.

---

## 7. Line-count bookkeeping (Commit D)

- `scheduling/utils.py` **before** removal: **1694 lines**.
- Dead string-literal blocks removed (contiguous ranges, bottom-to-top): **26-45, 84-94,
  1091-1284, 1305-1617** — **538 lines deleted, 0 inserted**. These encompass the eight dead
  string blocks itemised in §2/§4 plus the separator lines between them.
- `scheduling/utils.py` **after** removal: **1156 lines** (1694 − 538). The MRO was re-verified
  post-removal and the full suite is **1037 passed**.
- **Line-number drift:** §6's `utils.py` citations are pre-removal numbering. Commit D shifted
  everything below the old line 94 up by 31, so the three pandas-CoW writes are now at
  **902-907** (`.values[:] =`) and **974-975** (`.replace(inplace = True)`); the
  `groups_query['header_id']` KeyError is now at **877**. `utils_mixin.py:620` is unchanged.
- `scheduling/utils_mixin.py` (656 lines) is **not** touched by Commit D.

---

## 8. Prompt 16 addendum (Phase 6b, commit `4886ae8`)

Prompt 16 rewrote the scheduler core, so **every line number in this map is pre-P16** (the
`fc5638d` state this document describes). Current counts: `scheduling/utils.py` **1508** (was
1156), `scheduling/utils_mixin.py` **762** (was 656). The MRO (§1) is **unchanged** — the five
methods still resolve to the mixin.

§6's three notes were all addressed by prompt 16:

- **C13** (process_step off-by-one) is **fixed** — the live slice end is now **inclusive**
  (`utils_mixin.py:242,276`, post-P16; the map's §2.1 cites the pre-P16 `229, 256`). It was
  fixed to the *intent*, **not** by copying the dead block's other behaviour, so the §2.1
  warning stands for those (strict_prioritization, iteration, timer). Measured **behaviourally
  neutral** on a purpose-built 4-step sheet — old exclusive == new inclusive, byte-identical
  (`test_block_unblock_off_by_one`); report item 3.
- **pandas 3.x Copy-on-Write** — all three writes named in §6 are fixed: the load arrays are
  built as **writable** numpy copies (`.to_numpy().copy()`, `utils.py:858,870`; the marker at
  `:847` calls the `.copy()` load-bearing), the in-place `.values[:] =` write is gone, and the
  `.replace({...}, inplace=True)` no-op is now `.map().astype(int)` (§6.5, `utils.py:1170`). The
  worker runs again on pandas 3.1.2 and the fixture schedule is byte-identical to the CoW-patched
  baseline (report item 1).
- The `check_dependencies` no-first-step `return False` is **preserved**.

New in P16 and not mapped above: §1 column map (`step_columns` list → `col` dict via
`_load_steps_frame`); §4 `get_category_tree`/`get_qualified_resources` rewrite; §5
`SCHEDULER_RESOURCE_ORDER` gate; §6.8 `select_group_flags_batch` vectorisation; §7
`availability_set` restructure + `_business_hours_mask`; §9 atomic write-back (`bulk_create`);
§8 exception taxonomy (`scheduling/exceptions.py`). Full measurement-backed findings, including
the §7.4 `isin`→boolean-mask result that is **measured slower** (kept for correctness): the
prompt-16 §11 report in `prompts/90-session-log.md` (2026-12-16).

---

## 9. Prompt 26 addendum (phase 8f): the chain-path crash repair and the C15 copy deletion

Two commits touch `_check_chain_availability` (`scheduling/utils_mixin.py`, now at
**:410-519**; every line number elsewhere in this map is pre-P16):

1. **Crash repair (`8f056b8`).** The function's two `np.where` lookups ran against
   `self.tool_ids`/`self.operator_ids` - Python *lists* (`utils.py:979`) - so
   `resource_ids == resource_id` was the scalar `False`, and NumPy >= 2 rejects
   `np.where(False)` with `ValueError: Calling nonzero on 0d arrays is not allowed`. The
   chain path therefore crashed the whole scheduling run on **every call** whenever
   `strict_prioritization` was on and a step had `chain & chain_needed`; no fixture ever
   entered the path, so nothing caught it (prompt 26 §5(b) asked exactly that question).
   Both lookups now go through the numpy mirrors (`tool_ids_np`/`operator_ids_np`). Under
   NumPy 1.x the same lines silently selected zero columns, so the writes never fired there
   either - **the verdicts are unchanged by the repair**. Guards, all in
   `tests/test_scheduling_worker.py`: `test_chain_availability_does_not_raise_with_list_ids`
   (unit pin - list ids, production shape), `test_chain_that_fits_is_scheduled` and
   `test_chain_refused_when_follower_tool_busy` (the DB fit/no-fit pair; before prompt 26
   **no test reached the function at all**).

2. **The C15 deletion (prompt 26 §4).** The per-step `(intervals × resources)` copy of the
   load matrix, the current-step write, the chain-step write, the `first_index` selection
   and the two `np.where`s that addressed them are **deleted**; the function reads the load
   matrix, never a copy. Why that is exactly equivalent, not "probably": the walk advances
   `start_index = stop_index` before every read, so no read window ever contains a row this
   function wrote, and the copy was discarded at return - the writes were unobservable. The
   `first_index` selection went with the writes because nothing read it once they were gone
   (§4 addendum; leaving it would also fail ruff F841). Enforced by
   `test_chain_availability_matches_the_copy_reference` - a 642-configuration differential
   sweep (3 matrix sizes × 4 fill patterns × chain lengths 0-5 × same-day × resource-order
   mode × direction, plus 6 edge and 60 seeded-random configs) against a verbatim
   transcription of the copy-and-write version, which passed **before** the deletion and
   **after** it.

Measured (prompt 26 §5(c), scratch benchmark): 3000 intervals × 200 resources × 200 chained
steps at 50% occupancy, 600 (interval, step) pairs × 3 passes, best pass **33.81 s → 30.26 s**
(56.3 → 50.4 ms/call, −10.5%); tracemalloc peak **0.6 MiB → 0.0 MiB** - the copy was one live
586 KiB matrix per call, i.e. 343 MiB/pass of churn, now zero. **Regime: interpreted Python**
(`cython.compiled = False`) on x86_64, Python 3.14.4, numpy 2.5.5 - production may run the
mixin Cython-compiled, where a numpy `.copy()` behaves differently relative to the surrounding
loop; do not extrapolate these numbers to that regime.

Nothing moved: the five-file scheduling set is identical before and after the deletion
(`170 passed`; only deprecation-warning ordering and wall time differ between runs), the
worker set `33 passed`, the full suite `1170 passed`, and `tests/golden/utilization.csv` is
untouched.