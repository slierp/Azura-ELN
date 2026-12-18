# 26 — Phase 8f: the scheduler's per-step matrix copy (`C15`)

You are working on the Azura-ELN Django backend at `/home/ronald/git/Azura-ELN/backend`
(`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2
for the environment facts. This is prompt `26` of the Phase 8 wave (`20-phase-8-hardening.md`);
read §0, §4 and §5 of that file first — **read it, do not implement it**.

**Preflight.** Must hold, or stop and tell me:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q tests/test_scheduling_worker.py tests/test_scheduling_contract.py tests/test_scheduling_jobs.py tests/test_scheduling_items.py > /tmp/sched0.log 2>&1; echo "exit=$?"; tail -3 /tmp/sched0.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -c "import numpy, pandas; print(numpy.__version__, pandas.__version__)"

**This prompt must not change a single scheduled minute.** If any pinned schedule or
`tests/golden/utilization.csv` moves, the change is wrong — not the golden file (`20` §5).

## 0. Ground rules

- bash on Linux; append `; echo "exit=$?"` where an exit code matters and read it back.
- The `.venv` is already active — never `source .venv/bin/activate`.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first.
- **Ask me before:** `git push`/`reset`/`clean`; a non-scratch DB; `rm -rf` outside `.tmp`; a new
  dependency; changing any URL path, verb, or response field.
- **No new dependencies and no new algorithm.** This is a deletion, not an optimisation rewrite. If you
  find yourself wanting to restructure the chain walk, stop and write it up as a proposal instead.
- `scheduling/utils_mixin.py` is **Cython pure-Python mode**: `import cython as ct`, `@ct.cclass`,
  `@ct.ccall`, `@ct.cfunc`, `ct.int` / `ct.bint` / `npt.NDArray[...]` annotations
  (`docs/scheduling-map.md` §5 records that it is installed-but-not-compiled in this environment, so
  tests exercise the Python path; `cython/setup.py:38-43` compiles it in a build). Keep that style;
  do not "clean up" annotations you did not have to touch.

## 1. The finding — measured

`scheduling/utils_mixin.py:410-533` `_check_chain_availability()`:

- `:440-442` — `resource_id_np = np.where(resource_ids == resource_id)`,
  `resource_load_np_copy = resource_load_np.copy()`,
  `resource_load_np_copy[start_index:stop_index, resource_id_np] = True`;
- `:522` — a second write of the same kind, inside the chain loop;
- `:497` — the function's **only read** of the copy:
  `df1 = resource_load_np_copy[start_index:stop_index]`;
- `:533` — `return chain_available`. The copy is a local; it is never returned, stored on `self`, or
  passed anywhere.

The matrices are `(intervals × resources)` boolean arrays (`self.tool_load_np`, `self.operator_load_np`
— assigned at `:423` / `:430`). So the cost of one call is one full allocation plus a full copy of that
matrix. The call happens from `_process_step` at `:161` (tool) and `:183` (operator), i.e. once per
**(interval candidate × step)** for every step with `chain_needed` — and `:128-129` disables chaining
unless `strict_prioritization` is on, so when an operator *does* turn strict prioritisation on, they pay
this O(intervals² × resources) memory traffic. That is the case that was never measured.

## 2. Why the copy is inert — verify, then write it up

The chain walk advances **strictly forward**: `:467-468` set `start_index = stop_index` and
`stop_index = start_index + no_intervals_chain`. Therefore:

- the current step is written into `[interval_index, interval_index + n)`;
- the first read happens at the *advanced* window `[interval_index + n, …)`, which does not overlap it;
- every later write is at a window at or beyond every later read's start;
- `same_day_needed` (`:475-490`) and the bounds check (`:470-472`) only ever `break`.

So no read window ever contains a row that this function wrote. The copy's contents are identical to
`resource_load_np` on every window it reads, and the writes are unobservable because the copy is
discarded. **Deleting the copy and the two writes is exactly equivalent — not "probably equivalent".**

Do not take my word for it. §3 requires you to (a) re-derive the argument against the code as it is
today, and (b) prove it experimentally. If your derivation disagrees with mine, **stop and show me the
line that makes you disagree** — that is the single most valuable output this session could produce.
## 3. Task 1 — the equivalence proof, before the deletion

Two proofs, both before the edit, both kept as artifacts of the session.

**(a) A direct differential test.** `cython.cfunc` / `cython.ccall` are no-ops at runtime in pure-Python
mode (verify: `.venv/bin/python -c "import cython; print(cython.cfunc(lambda x: x)(1))"`), so
`WorkerProcessMixIn._check_chain_availability` **is callable from Python**. Write a test that:

1. Instantiates the mixin and sets only what the function reads — `tool_ids`, `tool_ids_np`,
   `tool_load_np`, `tool_load_max_np` (plus the `operator_*` equivalents), `intervals` (timezone-aware
   datetimes long enough for the walk), `all_steps_np` (a 2-D object array), `col` (the column-name
   mapping — read `scheduling/utils.py` for how it is built and reuse it rather than hand-rolling keys),
   `time_interval_int`, and `deterministic_resource_order` both ways if the `:509` path is reached.
2. Implements, in the test file, the **reference algorithm** — today's copy-and-write version, verbatim
   in plain numpy.
3. Runs both over a seeded sweep: several matrix sizes, several fill patterns (all free, all busy, busy
   only inside the chain window, busy only in the current window), chain lengths 0-5, `same_day_needed`
   on and off, and `start + n` beyond `len(intervals)`. Assert the two agree on `chain_available` **and**
   that the production call leaves `tool_load_np` bit-identical (it must: today it writes only to a copy).

If any configuration disagrees, you have found a live scheduling defect: stop and report it.

**(b) The existing behavioural net.** Run before touching anything, and keep the output:

    cd ~/git/Azura-ELN/backend && mkdir -p .tmp && .venv/bin/python -m pytest -q tests/test_scheduling_worker.py > .tmp/sched-before.log 2>&1; echo "exit=$?"; tail -3 .tmp/sched-before.log

Four test names in that file are referenced from comments in `scheduling/` and **must keep existing**
(`test_block_unblock_off_by_one`, `test_resource_selection_gate`, `test_completion_uses_le_zero`,
`test_weekday_bit_order_matches_convert_weekdays`). They are not about chaining; they are listed because
a careless edit to this file breaks them first.

## 4. Task 2 — the deletion

In `_check_chain_availability()`:

- delete `:441` (`resource_load_np_copy = resource_load_np.copy()`) and `:442`;
- change `:497` to read `resource_load_np[start_index:stop_index]`;
- delete the `:522` write;
- **then check `:440` (`resource_id_np = np.where(...)`) and `:520` (`resource = np.where(...)`)**: both
  exist only to address the copy, so both become dead. Deleting them is part of the change — leaving
  dead `np.where` calls behind makes it slower, not faster. Verify with
  `grep -n 'resource_id_np\|resource_load_np_copy\|resource = ' scheduling/utils_mixin.py` that nothing
  else uses those names.
- leave a comment at the read site naming this prompt, §2's argument in two sentences, and the
  differential test that enforces it. That comment is load-bearing: a future reader's instinct is that a
  "safety copy" was lost, and without the reason they will put it back.

Nothing else in the file changes. No reformatting, no annotation churn, no renames.
## 5. Task 3 — prove nothing moved, then measure what improved

**(a) Behaviour.** Re-run the §3(b) command after the edit and diff the logs; the pass counts must be
identical. Then the full suite (`20` §4). Then specifically:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q tests/test_scheduling_worker.py tests/test_scheduling_contract.py tests/test_scheduling_jobs.py tests/test_scheduling_items.py tests/test_runsheets_utilization.py > .tmp/sched-after.log 2>&1; echo "exit=$?"; diff .tmp/sched-before.log .tmp/sched-after.log && echo "IDENTICAL"

`tests/golden/utilization.csv` is compared by the utilization tests; regenerating it is a failure of
this prompt, not housekeeping.

**(b) Chaining coverage.** Read `tests/test_scheduling_worker.py` and state whether **any** existing
test reaches `check_chain_availability` — i.e. whether any fixture sets a step's `chain_needed` together
with `Globals.strict_prioritization`. If none does, say so plainly and add the two that are missing: a
chain that **fits** (the step and its followers get scheduled) and a chain that does not (a follower's
tool is busy in the window, so the chain is refused and the schedule differs). Without a test that
enters the function, "the suite is green" says nothing about §2.

**(c) Performance.** A scratch benchmark under `.tmp/` (committed only if you make it a proper
`scripts/` tool with a docstring and no side effects): build the largest realistic
`WorkerProcessMixIn` state you can — a few thousand intervals, a couple of hundred resources, a couple
of hundred steps with `chain_needed` and `strict_prioritization` on — and time
`_check_chain_availability` across all (interval, step) pairs, before and after. Report:

- the numbers, with iteration counts and the machine caveat;
- peak allocation (`tracemalloc`) — the ledger's complaint about `C15` is memory churn as much as
  wall time;
- **the honest limitation:** this environment runs the mixin as interpreted Python, while production may
  run it Cython-compiled, where a numpy `.copy()` behaves differently relative to the surrounding loop.
  State which regime your numbers describe; do not extrapolate to the other.

If the improvement is not measurable, **say so** and let me decide whether the deletion still earns its
diff. It probably does — an allocation that demonstrably affects nothing should not be paid for — but
that is my call on your numbers, not yours to pre-empt.

## 6. Task 4 — documentation

- `docs/scheduling-map.md`: §5 (cython status) and wherever `_check_chain_availability` is described —
  record that the load matrix is read, never copied, and why (§2's two sentences plus the test name).
- `docs/ledger.md`: the `C15` row becomes `fixed` with the differential test as evidence, or
  `deferred-approved` if §5(c)'s numbers made you recommend against it. Existing row format; `27` does
  the full reconciliation afterwards.
- If a build/runbook mentions this function, update it: `grep -rn 'chain' docs/` to find them.

## 7. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q > .tmp/all.log 2>&1; echo "exit=$?"; tail -3 .tmp/all.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -n 'copy()\|resource_id_np\|resource_load_np_copy' scheduling/utils_mixin.py; echo "exit=$?"

The last command must show no chain-load copy. If other, legitimate `copy()` calls appear in the file,
list them and explain why each is not the same pattern.

## 8. Report format

1. Your own derivation of §2, with line numbers, ending in agree or disagree.
2. The differential test, the size of its sweep, and its result against **today's** code (it must pass
   before the edit — that is the point).
3. Whether any pre-existing test entered `check_chain_availability`, and the tests you added if not.
4. The before/after scheduling logs and the `IDENTICAL` line.
5. The benchmark numbers, the regime they describe, and your recommendation.
6. `git diff --stat`.

## Session log

*(fill this in when the prompt is finished)*


