# 20 — Phase 8: post-Phase-7 hardening wave — overview and dispatch

**This file dispatches; it is not itself a task.** Read it once, then open a fresh session
and paste exactly one of `21`–`27`. Do not implement anything from this page: it carries the
**evidence** for every finding so a sub-prompt's work can be checked against it, but only the
sub-prompts carry a definition of done. Running this page as a task produces an
unverifiable half-change.

Phase 8 is the work produced by a full review of the backend **after** prompts 01-19 landed.
That review confirmed the rebuild: 1137 tests collected and green, `ruff check` and
`ruff format --check` clean, `manage.py check` exit 0, `makemigrations --check --dry-run`
exit 0. It also found one **live production 500**, one **security property that is not
actually enforced in the shipped process model**, one **interpreter floor that crept in
through the formatter**, and a set of **ledger rows that no longer describe the code**.

## 0. Ground rules (every sub-prompt repeats them; they are non-negotiable)

- Shell is **bash** on Linux. Where an exit code matters, append `; echo "exit=$?"` and read
  it back. Non-zero means it failed, however tidy the output looks.
- Repo path `/home/ronald/git/Azura-ELN/backend`. The `.venv` is **already active** — never
  run `source .venv/bin/activate`; `.venv/bin/python` is equally fine.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first,
  `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; any non-scratch DB; `rm -rf` outside `.tmp`;
  a new runtime dependency; changing any URL path, verb, or response field.
- **The HTTP API contract is frozen** (the frontend is frozen). An additive route or an
  additive response field is allowed only where the sub-prompt says so, and must be written
  into the relevant `docs/api/*.md` in the same commit.
- Read before you write. Plan, implement, verify with real output. Never mark your own
  definition of done — paste the command output.

## 1. Findings, with the evidence that was measured

Verified on this checkout on 2026-12-17. Re-verify each before you rely on it — line numbers
move when a sub-prompt lands.

| ID | Sev | Finding | Where (measured) | Closed by |
|---|---|---|---|---|
| **F14** | **P1** | `create-{profiles,resources,runsheets}-internal-backup` answers **Django's HTML 500** on any database holding a `Group` or `Step` row. `write_payload()` does a bare `json.dump(serializer.data)`; the `header_id` produced by the `fields = "__all__"` backup serializers is a raw `UUID` from a `PrimaryKeyRelatedField`, which the stdlib encoder refuses (`TypeError: Object of type UUID is not JSON serializable`). The pickle codec this replaced never noticed. **A test asserts the crash.** | `shared/backup.py:199-207`; `tests/test_runsheets_contract.py:1935` `test_internal_backup_crashes_as_soon_as_a_group_or_step_row_exists` expects `(500, HTML500)`; documented as open at `docs/api/runsheets.md:372` and `:450` | `21` |
| **H1** | **P2** | The cache enforcing the auth rate limits is **per-process**, while production runs **4 uwsgi workers**. With `LocMemCache` the OTP attempt cap is effectively 4× its configured value, a spent 2FA handoff token is replayable against the other three workers, and a spent password-reset marker is per-worker. | `backend/settings/base.py:313-320` (`LocMemCache` default); `backend/settings/prod.py` never overrides `CACHES`; `uwsgi/uwsgi.ini:12` `processes = 4`; consumers `shared/utils.py:287,290` (handoff spend marker), `:305-310` (attempt counter), `:352,354` (reset marker) | `22` |
| **H2** | **P2** | Logout does **not** invalidate the auto-login credential, and a password change does neither. `verify_exp` **is** already enforced (the ledger's S14 wording is stale) — the real gap is that `User.openid`, the value the cookie is matched against, is never rotated. `openid` additionally has **no index and no unique constraint**, so every auto-login is a sequential scan of `User`. | `shared/models.py:24`; `shared/views.py:558-569` `LogoutView`; `shared/views.py:457` `User.objects.filter(openid=payload["oid"]).first()`; `shared/views.py:727,735` password-reset writes | `23` |
| **H3** | **P2** | `docs/ledger.md` states things about the code that are **no longer true**, in the direction that makes the ledger look more honest than the code is; and two genuinely open rows are described wrongly. | `docs/ledger.md:129` (C9 "write-side `MinValueValidator(1)` … I found no test") vs. `runsheets/models.py:90` + `resources/models.py:68` which have it; `docs/ledger.md:151` (C31 "database-level uniqueness … still NOT added") vs. `resources/migrations/0003_integrity_constraints.py:64-67` adding `unique_qualification_pair`; `docs/ledger.md:131` (C11 "uninitialised `if/else`") — the branches are exhaustive over a boolean; `docs/ledger.md:62`/`:150` (C30); `docs/ledger.md:122` (C2) | `27` |
| **H4** | **P3** | The repository **silently raised its interpreter floor to Python 3.14**. `target-version = "py314"` makes `ruff format` rewrite every `except (A, B):` into PEP-758 parentheses-free form — a **syntax error on Python ≤ 3.13**. 16 such sites exist in 10 files. Nothing declares or tests a Python floor. | `pyproject.toml:15-16`; sites from `grep -rnE 'except [A-Za-z_][A-Za-z_.]*, [A-Za-z_.]+.*:' --include='*.py' --exclude-dir=.venv .` (16); no `requires-python` anywhere; `.github/workflows/backend-ci.yml` pins a single `python-version: "3.14"`, no matrix | `24` |
| **H5** | **P3** | Two quality gates Phase 7 installed are **not wired into CI**, so both regress silently: `pip-audit` and `mypy`. Two small robustness items land in the same pass (`create-random-headers` with an empty body; the `/healthz` error classes — measured **already correct**, prompt 25 asks you to prove it, not "fix" it). | `.github/workflows/backend-ci.yml` steps are only: ruff check, ruff format --check, `manage.py check`, `makemigrations --check --dry-run`, pytest. `requirements-dev.txt` already declares `pip-audit`, `mypy`, `django-stubs`. Current mypy run: **455 errors in 48 files, exit 1**. `runsheets/views/headers.py:236-238` does `int(request.data)` on `{}` | `25` |
| **C15** | **P3** | The scheduler copies a whole `intervals × resources` boolean matrix **per step, per interval attempt** while walking a resource chain. The review measured this copy to be **inert** (§2): the allocation is pure waste and removing it is exactly equivalent, not merely close. | `scheduling/utils_mixin.py:441` `resource_load_np_copy = resource_load_np.copy()`, writes `:442`, `:522`, sole read `:497`; callers `scheduling/utils_mixin.py:161`, `:183` | `26` |
| *(healthz)* | — | "`/healthz` catches the wrong exception class" — **measured not-a-defect**: `backend/health.py:37` imports `django.db.utils.Error as DatabaseError`, the base class of every Django DB error. `25` asks for a test that proves it, and for no code change. | `backend/health.py:37,100,120` | `25` (test only) |

## 2. The `C15` insight, stated once so nobody re-derives it

`_check_chain_availability()` (`scheduling/utils_mixin.py:410-533`) copies the load matrix,
mutates only `[start_index:stop_index, resource] = True` (`:442`, `:522`) and reads only
`[start_index:stop_index]` (`:497`). The chain walk advances strictly forward — `start_index =
stop_index` at `:467` — so **every read window is disjoint from every placement window made up
to that point**, and the copy is discarded at `:533` without ever being handed back. Therefore
the copy and its writes have **no observable effect**, and deleting them is a pure win. `26`
requires this to be **proven behaviourally** before it is trusted. Do not "restore the safety
copy" during review: it is protecting nothing, and that prompt documents why.

## 3. Order, and why that order

1. **`21` — F14.** A live 500 on a button the operator presses. Nothing else goes first.
2. **`22` — H1.** The smallest diff in the wave that closes a security property the docs
   currently claim is enforced.
3. **`23` — H2.** Needs a migration; keep it out of `21` so each diff is reviewable alone.
4. **`24` — H4.** Restoring the parens is mechanical but touches 10 files; land it before the
   CI change in `25`, which is what makes the floor *enforced* rather than intended.
5. **`25` — H5.** Wires the gates. Runs after `24` because one of its steps is that floor check.
6. **`26` — C15.** Performance; zero contract surface; run it alone so its golden-schedule
   evidence is unambiguous.
7. **`27` — H3.** The ledger reconciliation runs **last**: it has to describe what 21-26 did.

Do not merge two of these into one session. If an agent reports "I also did a bit of 24", stop
it and revert to the prompt boundary — the value of this wave is that each diff is small enough
to trust.

## 4. Verification matrix every sub-prompt must end with

Paste real output. A non-zero exit on any line means the session is not finished.

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && mkdir -p .tmp && .venv/bin/python -m pytest -q > .tmp/pytest.log 2>&1; echo "exit=$?"; tail -3 .tmp/pytest.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && git diff --stat; echo "exit=$?"

`makemigrations --check --dry-run` is meaningful here: `.gitignore` no longer excludes
`migrations/`, so drift fails CI (prompt 03's guard). **`1137` is the collection count you start
from**; a sub-prompt that adds tests raises it — say by how many, and make sure it goes up only
by the tests you added.

## 5. Out of scope for Phase 8

- **No refactor of the backup subsystem.** It is one clean module now (`shared/backup.py`,
  prompt 06). `21` fixes the encoder and the transaction boundaries, nothing else.
- **No key rotation.** `21` must not touch `BACKUP_ENCRYPTION_KEY`; rotation is an operator act
  (`docs/backup-rotation.md`).
- **No new cache technology beyond Django's own** (`22` uses `DatabaseCache`; Redis is not
  installed and adding it is my decision, not yours).
- **No typing cleanup** in `25` beyond establishing a baseline CI can enforce. 455 mypy errors
  are not a Phase 8 target.
- **No change to any schedule the scheduler produces** in `26`. If a byte of
  `tests/golden/utilization.csv` or a pinned schedule in `tests/test_scheduling_worker.py` moves,
  the change is wrong — not the golden file.

## 6. Session log convention

As in the rest of this library: after finishing a prompt, record the result in the `## Session
log` block at the bottom of **that** prompt file, and put anything cross-cutting (host facts,
corrections to this library, decisions that outlive the phase) at the end of `90-session-log.md`.


