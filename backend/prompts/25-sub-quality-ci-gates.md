# 25 — Phase 8e: the quality gates that exist but never run (`H5`), plus two robustness items

You are working on the Azura-ELN Django backend at `/home/ronald/git/Azura-ELN/backend`
(`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2
for the environment facts. This is prompt `25` of the Phase 8 wave (`20-phase-8-hardening.md`);
read §0, §4 and §5 of that file first — **read it, do not implement it**. `24` should be committed:
the first CI step here depends on its `--target-version py313` gate existing.

**Preflight.** Must hold, or stop and tell me:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check --target-version py313 . ; echo "exit=$?"   # exit=0 (prompt 24)
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m mypy > /tmp/mypy0.log 2>&1; echo "exit=$?"; tail -1 /tmp/mypy0.log

Expect that last line to read `Found 455 errors in 48 files (checked 107 source files)` with `exit=1`.
That number is §3's starting point — if yours differs by more than a handful, say so before continuing;
something above `24` already moved.

## 0. Ground rules

- bash on Linux; append `; echo "exit=$?"` where an exit code matters and read it back.
- The `.venv` is already active — never `source .venv/bin/activate`.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first.
- **Ask me before:** `git push`/`reset`/`clean`; a non-scratch DB; `rm -rf` outside `.tmp`; a new
  runtime dependency; **any dependency version change** — a `pip-audit` finding is *reported to me*,
  never silently upgraded, never silently `--ignore-vuln`'d; changing any URL path, verb, or response
  field (one exception is listed explicitly in §4, and nothing else).
- CI must stay secret-free and must not gain a deploy step (prompt 19 §6 is emphatic about both).
- Read before you write.

## 1. The finding — the gates are installed and unplugged

`.github/workflows/backend-ci.yml` runs five steps: `ruff check .`, `ruff format --check .`,
`manage.py check`, `makemigrations --check --dry-run`, `pytest -q`. Everything else the project claims
to rely on is manual, which means it is not a gate.

- **`pip-audit`** is declared in `requirements-dev.txt` (with a comment saying it audits
  `requirements.txt`) and has never run in CI. As of 2026-12-17 a local
  `.venv/bin/python -m pip_audit -r requirements.txt --progress-spinner off` reports
  **`No known vulnerabilities found`**, exit 0 — so the baseline is green and adding the step is free.
  Verify that yourself; advisories appear daily, and the step exists for the day they do.
  (Note `--progress-spinner off`: the value `none` is not accepted by this version and the command
  exits 2 without auditing anything. A gate that fails to run and prints usage text is worse than no
  gate, because it looks like it ran.)
- **`mypy`** is configured in `pyproject.toml` `[tool.mypy]` — prompt 19 §2 consolidated two stale
  config files into it and recorded the measured reasoning there (`disallow_untyped_calls = false`
  because switching it on takes 701 → 2799 errors; `scheduling/utils_mixin.py` excluded because
  Cython's `ct.*` annotations are not mypy's problem). It reports **455 errors in 48 files, exit 1**
  today, so it cannot go into CI as a pass/fail step — and today nothing stops it getting worse.

The shape of both problems is the same: Phase 7 bought the tools and left them unplugged, so each is
free to regress silently. A gate that runs nowhere is not a gate.
## 2. Task 1 — `pip-audit` in CI

Add a step to `.github/workflows/backend-ci.yml` that:

- audits `requirements.txt`, **not** `requirements-dev.txt`, with a comment saying why — the runtime
  manifest is what executes on the server;
- fails the job on a finding;
- records in that same comment the escape hatch (`--ignore-vuln <ID>`) and the rule that using it needs
  my explicit approval *and* a comment in the workflow naming the reason and the review date. Never add
  an ignore on your own initiative.

Keep the job's existing structure, `env`, and `working-directory: backend`. The step needs network
egress to the vulnerability service; if that ever becomes unavailable the step must fail loudly, not
report success.

Report the first run's output verbatim. If a vulnerability exists by the time you run it, **do not fix
it**: report the ID, package, severity and what a fix would cost, and stop.

## 3. Task 2 — a mypy gate that cannot ratchet upward

Do not "fix 455 errors" (out of scope per `20` §5) and do not add `|| true` (that is how a gate dies).
Implement a **non-regression baseline**:

1. Commit `mypy-baseline.txt`: the current errors **normalised** as `path: error-code → count`, one
   sorted row per pair. Not raw mypy output — raw output carries line numbers and dies on the first
   harmless edit two files up.
2. Add `scripts/mypy_gate.py`. The `scripts/` directory exists and already holds `schema_diff.py`;
   follow its style. The script runs mypy, normalises identically, compares, and:
   - **fails** if any `(file, code)` count increased, or a new pair appears;
   - **prints, does not fail on**, decreases — so the baseline can be refreshed in a deliberate,
     separate commit;
   - prints one summary line, e.g. `mypy: 455 errors, baseline 455, 0 regressions`.
3. Wire it as a CI step. It must not need the PostgreSQL service: mypy is a static pass, and
   `DJANGO_SETTINGS_MODULE` is already in the job's `env` if django-stubs wants it.
4. **Prove the gate bites**: introduce one deliberate type error, show the step failing locally, revert,
   show it passing. Without that demonstration the deliverable is not accepted.

Constraints: do **not** loosen `[tool.mypy]` to make the gate pass, and do **not** add `# type: ignore`
comments to lower the number — that trades a loud error for a silent one and makes the baseline lie.
If you think a `[[tool.mypy.overrides]]` entry is genuinely right, propose it in the report; do not
commit it here.

## 4. Task 3 — `create-random-headers` on an empty `Step` table

`runsheets/views/headers.py:299-306`, inside the retried transactional batch:

    steps = Step.objects.values()
    for i in range(random.randint(0, 52)):
        random_step_index = random.randint(0, len(steps) - 1)

On a database with **no `Step` rows** — a fresh install, or after `restore-runsheets-backup` —
`len(steps) - 1` is `-1`, `random.randint(0, -1)` raises `ValueError`, and the response is Django's
**HTML 500**. It is also **nondeterministic**: 52 of 53 calls crash and one does not, which is exactly
what an "intermittent bug" report looks like.

The route is superuser-gated *and* `settings.DEBUG`-gated (`runsheets/views/headers.py:232-233`;
`tests/test_runsheets_contract.py:165` and `:414-423` pin `500 {"detail":"Not in debug mode!"}` for
non-debug callers), so this is a dev/ops tool rather than a production exposure — but a dev tool that
HTML-500s on a fresh database is a bad first hour for whoever stands the system up.

Fix: refuse when there is nothing to copy, **before** the first header is written — the batch is inside
a retried transaction, so a refusal partway through a batch is worse than the bug it replaces.

**A contract decision I want made explicitly, not implicitly.** This project's `APIException` is DRF's
base exception, i.e. status **500** with a JSON body — that is what "Not in debug mode!" is, and
`tests/test_runsheets_contract.py:423` pins it. So "answer 400" means raising `ValidationError` or
`ParseError` (both already imported at `runsheets/views/headers.py:21`), not `APIException`. Pick one,
state the wire response you produce (status code **and** body), and justify it against the frozen-
contract rule. My position: a debug-only route refusing with 400 is not something the frontend can
observe. If you disagree, produce the existing `APIException` shape instead and say why. Either way,
record the decision in `docs/api/runsheets.md` beside the `create-random-headers` row **and** in the
ledger's contract-decision table (prompt 19 §1) — a decision nobody wrote down is a decision not taken.

Tests: the empty-`Step` case needs `@override_settings(DEBUG=True)` (the normal path is already pinned
at `tests/test_runsheets_contract.py:414-423`; yours is the other side of it). Also add the
deterministic case with **exactly one** `Step` row: the batch must succeed — `random.randint(0, 0)`
already allowed that, and this proves you have not quietly disabled the feature.
## 5. Task 4 — prove the `/healthz` exception coverage (test only, no code change)

A finding worth having on the list said `/healthz` catches `django.db.DatabaseError` and so misses
psycopg errors. **Measured, that is not true**, and writing the "fix" would have made it worse:
`backend/health.py:37` reads

    from django.db.utils import Error as DatabaseError

`django.db.utils.Error` *is* the base class Django wraps every database failure in —
`OperationalError`, `ProgrammingError`, `InterfaceError`, `IntegrityError` all descend from it — and
`backend/health.py:63-67` already documents that psycopg3's `QueryCanceled` surfaces as a
`django.db.utils.OperationalError`. The two `except DatabaseError:` sites are at `:100` and `:120`.

So the task here is a **test that makes the claim durable**, not a change to the handler:

1. Read `backend/health.py` end to end and `tests/test_healthz.py` in full before writing anything —
   the file already has a documented contract (200/503, connection restored afterwards, etc.).
2. Add a parametrised test that patches the health check's query path to raise each of
   `django.db.utils.OperationalError`, `django.db.utils.ProgrammingError` and
   `django.db.utils.InterfaceError`, and asserts each yields the documented 503 (not a 500) and leaves
   the connection usable.
3. Add one test asserting the *negative*: a non-database exception is **not** swallowed into a 503 — it
   must propagate, because a health endpoint that turns a programming error into "database is down"
   sends the operator to the wrong console. If the current code does swallow it, that is a real finding:
   report it, do not quietly fix it here.
4. Write two sentences in `docs/deployment.md` §8 (Health) recording which exception classes are
   covered and by what test, so the next reviewer does not re-raise the dead finding. Then hand the
   dead finding to `27` for the ledger.

## 6. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && mkdir -p .tmp && .venv/bin/python -m pytest -q tests/test_healthz.py tests/test_runsheets_contract.py tests/test_structure.py > .tmp/gates.log 2>&1; echo "exit=$?"; tail -3 .tmp/gates.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q > .tmp/all.log 2>&1; echo "exit=$?"; tail -3 .tmp/all.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python scripts/mypy_gate.py; echo "exit=$?"          # the new gate, run locally
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pip_audit -r requirements.txt --progress-spinner off; echo "exit=$?"

The mypy gate must print its summary line and exit 0 with the committed baseline, and you must
separately show it exiting non-zero on an injected error (§3.4).

## 7. Report format

1. §1 re-measured: the CI step list, the pip-audit result, the mypy count.
2. The workflow diff, in full, with every added comment intact.
3. `mypy-baseline.txt` size (rows, not raw bytes), the gate's local output, and the injected-failure
   demonstration.
4. The `create-random-headers` decision: status code + body you chose, why, and the two places you
   recorded it.
5. The `/healthz` tests and the answer to §5.3 — does a non-DB exception propagate today?
6. Which of the four tasks you consider *not* fully closed, and what would close them.
7. `git diff --stat`.

## Session log

**2026-12-18 — executed.** All four tasks landed; every Definition-of-Done command exits 0.
Three code commits: `0f37fc9` (Task 3), `1ada583` (Task 4), `26796c8` (Tasks 1+2), plus the
docs commit that carries this log. Suite **1161 → 1166 (+5), none deleted**; ruff format
**159 → 160 files** (the new gate script).

**Preflight deviation, attributed before continuing — §0 requires it on the record.**
`python -m mypy` measured **`Found 462 errors in 53 files (checked 109 source files)`**, not the
expected `455 / 48 / 107`. Attribution is measured, not argued: a git worktree at the pre-wave
commit `93c58be` reports exactly **`Found 455 errors in 48 files (checked 106 source files)`**,
so the whole delta belongs to prompts 21–24, which landed *after* the 455 figure was recorded
(`docs/ledger.md` Q4 still says "455 across 48 files" and is stale — left for the owner to
re-record). The drift is the wave's own committed work (F14's backup rewrite, H1's cache, H2's
openid rotation + migration `0003`, H4's floor + tests), nothing unexplained moved, so the
baseline was adopted from the measured tree at 462 and work proceeded. The worktree was removed
afterwards.

**Task 1 — pip-audit runs in CI.** Step added after "Install dependencies"
(`.github/workflows/backend-ci.yml`): `python -m pip_audit -r requirements.txt
--progress-spinner off`, with the comment §2 asks for — why `requirements.txt` and not
`requirements-dev.txt` (the runtime manifest is what executes on the server), that a finding
fails the job, the `--ignore-vuln <ID>` escape hatch with the approval + named-reason +
review-date rule, and the network-egress note. **Fail-loudly measured, not assumed:** pointed at
an unreachable service (`-s osv --osv-url http://127.0.0.1:9/v1/query`) pip-audit dies with a
`ConnectionError` and **exit=1**. Local baseline run, verbatim: **`No known vulnerabilities
found`**, exit=0 — no finding to report. The CI run itself has not executed yet (push needs the
owner's approval); the step is wired and verified locally.

**Task 2 — the mypy non-regression gate.** `mypy-baseline.txt`: **105 rows**, `462` errors total,
one sorted row per `(path, error-code)` pair, format `<path>: <error-code> <count>` (the §3 arrow
normalised away for greppability; the file header documents the format). `scripts/mypy_gate.py`
follows `schema_diff.py`'s style: module docstring with the exit-code contract, `argparse`,
`REPO = Path(__file__).resolve().parent.parent`. Contract: **exit 1** when any count increased or
a new pair appears; **prints, does not fail on**, decreases; one summary line
(`mypy: 462 errors, baseline 462, 0 regressions`); **exit 2** when mypy itself cannot run or the
baseline is missing/malformed — a gate that cannot run must not look like it passed. `--update`
rewrites the baseline for a deliberate, separate commit (first creation is quiet about the missing
file; a malformed row is still reported). mypy's own exit code is deliberately *not* the gate's:
0 and 1 are both parseable outcomes. `[tool.mypy]` untouched, no `# type: ignore` added.
**§3.4 proof:** injecting `gate_demo: int = "not an int"` into `runsheets/views/headers.py` gave
`mypy: 463 errors, baseline 462, 1 regressions` + `REGRESSION runsheets/views/headers.py:
assignment 11 -> 12`, exit=1; after revert, exit=0 with the clean summary. CI step runs it with
**no database** (django-stubs reads `django_settings_module` from pyproject.toml; the job's
AZURA_* env drives the settings module; the absent `settings_local.py` is the designed shape).
The step comment also records that `requirements-dev.txt` is unpinned, so a mypy bump in CI shifts
counts and the gate then fails loudly for a hand refresh — the behaviour you want.

**Pre-existing config wart, reported not fixed:** mypy prints
`pyproject.toml: [module = "test_*"]: Patterns must be fully-qualified module names` (the legacy
permissive override at `pyproject.toml:191`). §3 forbids touching `[tool.mypy]` to make the gate
pass, so it stays; the proposal for the owner: rename the override patterns to fully-qualified
forms (`tests.*`, `conftest`, `schema_diff`, …) and refresh the baseline in the same commit —
whether mypy currently applies or ignores the invalid pattern, the baseline captures the measured
behaviour either way.

**Task 3 — `create-random-headers` on an empty `Step` table. Decision: 400, `ParseError`.**
Wire response: **400** `{"detail":"No steps to copy! Create at least one step first."}`, raised
*after* the `int(request.data)` parse and *before* `create_header_atomically(write)` — guard
order preserved (`{}` under DEBUG=True still answers the pinned 500 `Invalid input!`), and the
refusal happens before the first header is written, per §4. Why `ParseError` and not
`ValidationError`: the prompt's "both already imported" is only true for `ParseError`
(`headers.py:21` imports `APIException, AuthenticationFailed, NotFound, ParseError`), it is this
module's existing refusal vocabulary (`Unknown experiment sheet state!`,
`Experiment sheet deletion is disallowed…`), and prompt 14's measured ledger note records that a
DRF `ValidationError` wraps a bare string in a list while `ParseError` renders `{"detail": "…"}`.
Justification against the frozen-contract rule: the route is superuser- and `DEBUG`-gated, so in
every real deployment the observable cells remain the 403s and the 500 `Not in debug mode!`
(`tests/test_runsheets_contract.py:418`, untouched, still passing); the cell that changed —
Django's HTML 500 under `DEBUG=True` — was a defect, not a contract. Recorded in
`docs/api/runsheets.md` §3.1 (the row) and §13 (the defect paragraph now reads "Fixed by prompt
25 §4"), and in `docs/ledger.md` §5.10. Tests: the prompt-12 crash pin was **rewritten in place**
as `test_create_random_headers_refuses_when_there_are_no_steps_to_copy` with
`@override_settings(DEBUG=True)` as §4 names; `test_create_random_headers_succeeds_with_exactly_one_step_to_copy`
added (module `random` seeded with `20261218` so the copy count is deterministic — verified to
produce ≥1 copy); and `test_a_failed_random_batch_leaves_no_sheets_at_all` **re-planted with one
step** — it had been passing by accident, via the very crash this prompt fixes (an empty table
crashed the batch before the exploding `StepSerializer` could matter), so the §5 rollback property
was never actually exercised.

**Task 4 — `/healthz` exception coverage, test only.** Three new tests in
`tests/test_healthz.py` (10 → 14): the parametrised
`test_healthz_answers_503_for_every_database_error_class` over `OperationalError`,
`ProgrammingError`, `InterfaceError` (each asserts the documented 503 *and*, after
`monkeypatch.undo()`, that the connection still runs `SELECT 1`), and
`test_healthz_does_not_swallow_non_database_exceptions` asserting a `RuntimeError` **propagates**.
**§5.3 answer: yes, a non-DB exception propagates today** — the handler catches
`django.db.utils.Error` and nothing else, and Django's test client re-raises request exceptions
by default (`django/test/client.py:1054`), so the negative test passes against unmodified code;
nothing to report, nothing to fix. Hierarchy measured: `InterfaceError.__mro__` = `Error,
Exception` — it sits **outside** the `DatabaseError` subtree, which is the sharpest argument for
the handler importing `Error` (aliased) rather than the narrower `DatabaseError`; psycopg3's
`QueryCanceled` arrives as `OperationalError`, documented at `backend/health.py:63-67`. Two
sentences + the updated test list are in `docs/deployment.md` §8. The dead finding ("catches
`django.db.DatabaseError`, misses psycopg errors") is handed to **prompt 27** for the ledger.

**Friction, recorded:** the §3.4 injection revert ate `headers.py`'s trailing newline — ruff's
W292 caught it before the commit, `ruff format` restored it. No other surprises.

**Not fully closed:** Task 1's CI *run* (needs a push), and the two `[tool.mypy]` items above
(stale Q4 count, invalid override pattern) are proposals for the owner, not changes shipped here.


