# 22 — Phase 8b: the cache is per-process but production is not one process (`H1`)

You are working on the Azura-ELN Django backend at `/home/ronald/git/Azura-ELN/backend`
(`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2
for the environment facts. This is prompt `22` of the Phase 8 wave (`20-phase-8-hardening.md`);
read §0, §4 and §5 of that file first — **read it, do not implement it**.

**Preflight.** Must hold on a clean checkout, or stop and tell me:

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"        # exit=0
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q tests/test_settings.py > /tmp/ts.log 2>&1; echo "exit=$?"   # exit=0

## 0. Ground rules

- bash on Linux; append `; echo "exit=$?"` where an exit code matters and read it back.
- The `.venv` is already active — never `source .venv/bin/activate`.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first.
- **Ask me before:** `git push`/`reset`/`clean`; a non-scratch DB; `rm -rf` outside `.tmp`; a new
  runtime dependency; changing any URL path, verb, or response field.
- **The HTTP contract is frozen.** Nothing on the wire changes in this prompt. If you think it has
  to, stop — that means you found something else.
- **No Redis, no Memcached, no new dependency.** Django's own `DatabaseCache` only. Adding an
  external cache server is my decision.
- Read before you write.

## 1. The finding — measured

Production runs **four uwsgi worker processes** (`uwsgi/uwsgi.ini:12`, `processes = 4`), while the
Django cache — the thing that enforces the authentication limits — is **`LocMemCache`**: per-process
state with no sharing whatsoever.

    # backend/settings/base.py:313-320
    CACHES = {
        "default": {
            "BACKEND": env("AZURA_CACHE_BACKEND", "django.core.cache.backends.locmem.LocMemCache"),
            "LOCATION": env("AZURA_CACHE_LOCATION", "azura-locmem"),
            "TIMEOUT": int(env("AZURA_CACHE_TIMEOUT", 300)),
            "KEY_PREFIX": "azura",
        }
    }

`backend/settings/prod.py` **never overrides `CACHES`**, so a deployment that does not set
`AZURA_CACHE_BACKEND` silently runs four independent auth budgets. What each consumer protects:

| Consumer | Measured | Effect of 4 workers |
|---|---|---|
| `shared/utils.py:284-291` `consume_handoff()` — the one-attempt marker for the 2FA handoff token (`AUTH_HANDOFF_MAX_AGE`, default 300 s) | `cache.get(marker)` / `cache.set(marker, 1, …)` | A handoff token spent against worker A is **not spent** against B, C or D: the same single-use token is redeemable **4 times** |
| `shared/utils.py:294-310` `count_auth_attempt()` — the counter behind `AUTH_OTP_MAX_ATTEMPTS` (default **10**, `backend/settings/base.py:336`) | `cache.incr()` with `cache.add()` on `ValueError` | The cap is per-worker, so the real production ceiling is **40** guesses, not 10 |
| `shared/utils.py:342-355` — the password-reset single-use marker (gated by `AUTH_SINGLE_USE_RESET_TOKEN`, default **false**) | `cache.get` / `cache.set(…, PASSWORD_RESET_TIMEOUT)` | Even when an operator turns single-use reset tokens **on**, it is per-worker: enabling the setting does not do what its name says |
| `scheduling/views.py:119-136` — the iCal feed password read-through cache | `cache.get` / `cache.set` | Not a security property (staleness only), but it is why the cache is not simply deletable |

The code is honest about this — `shared/utils.py:296-301` literally says "on `uwsgi` with 4 workers
this budget is per-worker" — which is the problem: a documented truth that reduces a stated security
control to a quarter of itself. Verify every number above yourself before writing it up.

## 2. Task 1 — make the production flavour shared-state

Set `CACHES` in `backend/settings/prod.py` to Django's `DatabaseCache`, with the default backend
changed and the location defaulting to `azura_cache`, while keeping every value env-overridable in
the style the file already uses (`env("AZURA_CACHE_BACKEND", …)`) so an operator who *does* run
Redis needs no code change. Requirements and traps:

1. **Keep the env override.** Do not hard-code the backend and do not remove the `env(...)` calls.
2. **`dev.py` and `test.py` keep `LocMemCache`.** Requiring a cache table for `runserver` or for
   pytest is a downgrade with no security upside. Say so in a comment.
3. **`DatabaseCache` needs the table to exist.** If it does not, every cache operation raises, which
   in `login-otp` means a 500 on the auth path. That is a *new* failure mode you are introducing: it
   must be closed by §3 and §4, not left for the operator to discover in production.
4. **`incr` atomicity: measure, do not assume.** `LocMemCache` implements `incr` natively;
   `DatabaseCache` inherits `BaseCache.incr`, which is a read-then-write and is **not** atomic. Write
   a probe (scratch script under `.tmp/`, never committed) that proves what `incr` does on
   `DatabaseCache` in this Django version and report the result. Then state in the `CACHES` comment
   whether the OTP counter is now (a) shared but racy, or (b) shared and atomic, and why the outcome
   is still strictly better than four independent budgets. If you conclude a real atomic increment is
   needed, **describe** the smallest way to get one and ask me — do not build a custom cache backend
   inside this prompt.
5. **Update the now-stale docstring** at `shared/utils.py:294-303`. It explains why the counter is
   per-process; after your change it must explain that production is shared and which flavours still
   are not. A comment describing a fixed bug is a trap for the next reader.
## 3. Task 2 — the cache table must not be a silent 500

Both of these must exist before the change is safe:

1. **`manage.py createcachetable` becomes part of the documented deploy procedure.**
   `docs/deployment.md` §11 lists the deploy steps in order (dependencies → environment → migrations
   → static → checks → restart → verify); the cache table must appear there, next to `migrate`, with
   the exact command and a note that it is **not** a migration — `migrate` will never create it.
2. **A self-check, so a forgotten `createcachetable` fails loudly instead of 500-ing on a login.**
   Add a Django system check — register it where `backend/` already keeps its checks, or create
   `backend/checks.py` and wire it from an `AppConfig.ready()`; look at how `shared/apps.py` and
   `scheduling/apps.py` already do startup work and follow that convention rather than inventing a
   new one. The check must:
   - only complain when the configured backend is `DatabaseCache` **and** the table is absent;
   - be a `critical` `Error` whose `HINT` names `manage.py createcachetable`;
   - **not** touch the database when the backend is `LocMemCache` — `manage.py check` must stay
     DB-cheap, as prompt 02 §6.2 established (a test already enforces zero module-level ORM access;
     do not break it).

Report honestly whether inspecting `connection.introspection` at startup fits this codebase's style.
If you think it does not, propose the alternative (a documented `check --deploy` addition, or letting
cache operations degrade to *allow* with a loud log line — and note that degrading to allow is a
security decision that needs my approval, not yours).

## 4. Task 3 — tests

`tests/test_settings.py` already has the machinery: `_resolved(flavour="prod", env=_prod_env())`
(`:294-303`) loads a flavour in a subprocess and returns a dict, and `_prod_env()` (`:306-312`) is a
minimal env satisfying prod's fail-fast guards. Add there:

1. **A flavour guard:** `prod` resolves to a `DatabaseCache` backend with a non-empty `LOCATION`;
   `dev` and `test` still resolve to `LocMemCache`. Assert on the `BACKEND` string, not on an import.
2. **An override guard:** with `AZURA_CACHE_BACKEND` present in the env, prod honours it. This is what
   proves an operator can still move to Redis without a code change.
3. **A real sharing test, in `tests/test_shared_auth.py`** (where the auth limits live). The point of
   the change is that two *processes* see one budget, and no single-process cache test can show that.
   Do it honestly: build two independent cache connections from the same database-backed params —
   e.g. `django.core.cache.caches.create_connection("probe-a", params, "default")` and
   `…("probe-b", …)` — write the handoff marker through one and assert the spend check refuses it
   when read through the other; then prove the **same test shape fails** against `LocMemCache`. If
   you cannot make that second half work, say so explicitly instead of writing a test that would pass
   either way — a test that cannot fail is worse than no test.
4. **A migration-free note:** the cache table is deliberately **not** in `migrations`
   (`DatabaseCache` lives outside the migration graph). If `tests/test_migrations_baseline.py`
   documents the expected table set, add one line there so nobody "fixes" the missing table later.

## 5. Task 4 — documentation

- `docs/deployment.md`: a subsection under §5 (process model) stating that a cache holding
  cross-process state is mandatory with `processes = 4`, plus the §11 deploy step. Name the
  `uwsgi.ini:12` number explicitly — the two files must not drift apart silently; if it ever goes
  back to `processes = 1` the finding returns.
- `docs/api/shared.md`: wherever the OTP attempt limit or the 2FA handoff is described, correct the
  **scope** of the limit (per-deployment now, not per-worker).
- `docs/ledger.md`: add an `H1` row, status `fixed`, the test that proves it, and a residual-risk line
  about `incr` atomicity from §2.4. Keep the existing table format (`| ID | Status | Where |
  Evidence |`) — `27` reconciles the rest; do not restructure the file here.

## 6. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && AZURA_SETTINGS_FLAVOUR=prod AZURA_ALLOWED_HOSTS=localhost AZURA_SECRET_KEY=probe-key-0123456789abcdef AZURA_BACKUP_ENCRYPTION_KEY=1 .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && mkdir -p .tmp && .venv/bin/python -m pytest -q tests/test_settings.py tests/test_shared_auth.py > .tmp/cache.log 2>&1; echo "exit=$?"; tail -3 .tmp/cache.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q > .tmp/all.log 2>&1; echo "exit=$?"; tail -3 .tmp/all.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rn 'createcachetable' docs/ ; echo "exit=$?"

The second line must demonstrate §3: with the prod flavour and **no** cache table it must fail with
your new check; after `createcachetable` it must pass. Paste both.

## 7. Report format

1. The §1 numbers, re-measured by you (worker count, defaults, the four consumers).
2. The `incr` probe result and what it means for `AUTH_OTP_MAX_ATTEMPTS`, before and after.
3. `prod.py`'s final `CACHES` block and the new check, verbatim.
4. Both `check` runs from §6 — failing without the table, passing with it.
5. The sharing test, and an honest statement about whether it would fail against `LocMemCache`.
6. Docs changed, one line each.
7. `git diff --stat`.

## Session log

### Prompt 22 — shared cache for the prod flavour (H1) — done

**Defect.** `prod` never overrode `CACHES`, so production (four uwsgi workers,
`uwsgi/uwsgi.ini:12`) ran `LocMemCache`: four independent auth budgets — a one-attempt 2FA
handoff token redeemable four times, an effective `AUTH_OTP_MAX_ATTEMPTS` ceiling of 40
instead of 10, and `AUTH_SINGLE_USE_RESET_TOKEN` not single-use across workers even when
enabled. All §1 numbers re-measured before writing: `processes = 4` (`uwsgi.ini:12`),
`AUTH_HANDOFF_MAX_AGE` 300 (`base.py:347`), `AUTH_OTP_MAX_ATTEMPTS` 10 (`:348`),
`AUTH_ATTEMPT_WINDOW` 3600 (`:350`), `AUTH_SINGLE_USE_RESET_TOKEN` default false (`:354`),
and the four consumers (`consume_handoff` `shared/utils.py:284`, `count_auth_attempt` `:294`,
the reset marker, the iCal feed read-through cache in `scheduling/views.py`).

**Fix.**
- §2: `backend/settings/prod.py` now defines `CACHES` with
  `BACKEND = env("AZURA_CACHE_BACKEND", "django.core.cache.backends.db.DatabaseCache")` and
  `LOCATION = env("AZURA_CACHE_LOCATION", "azura_cache")`, `TIMEOUT`/`KEY_PREFIX` unchanged
  from `base.py` — every value stays env-overridable, so an operator on Redis needs no code
  change. `dev.py`/`test.py` keep `LocMemCache` with a comment saying why. The `base.py`
  `CACHES` comment and the `shared/utils.py::count_auth_attempt` docstring were rewritten to
  match reality (production shared, dev/test still not, and why that is the right split).
- §2.4 probe: `BaseCache.incr` (`django/core/cache/backends/base.py:275-285`) is a
  non-atomic get → +delta → set; `DatabaseCache` does not override it, `LocMemCache` does
  (under `self._lock`). Measured with a scratch probe (`.tmp/incr_probe.py`, never committed):
  4 threads × 25 incr against one key → **75 of 100 lost** on DatabaseCache, **0** on
  LocMemCache; a deterministic interleave loses 1 of 2. The OTP counter is therefore
  **(a) shared but racy** — it can only under-count, never fabricate attempts — which is
  still strictly better than four independent budgets (deterministic 4× ceiling, replayable
  tokens). A real atomic increment (dedicated counter table + `INSERT ... ON CONFLICT ...
  DO UPDATE ... RETURNING count`, or `SELECT ... FOR UPDATE`) is described in
  `docs/ledger.md` §8 as an operator decision; **not built** (the prompt forbids a custom
  cache backend here).
- §3: new `backend/checks.py` — `CHECK_ID = "azura.E001"`, `check_cache_table_exists()`
  registered as an `Error`, wired from `shared/apps.py::SharedConfig.ready()` (the convention
  `scheduling/apps.py` already uses). Fires only when the configured backend subclasses
  `BaseDatabaseCache` and `introspection.table_names()` reports the table absent; returns
  early for LocMem (never opens a connection — `manage.py check` stays DB-cheap), and
  swallows `DatabaseError` (a check must not crash on an unreachable DB). The HINT names
  `manage.py createcachetable` and states it is **not** a migration. Introspection at
  startup fits this codebase's style: it is one catalog query, guarded, and the alternative
  (probing on first cache use) would 500 the auth path before any check ran.
- §4.3 **deviation**: the prompt sketches `caches.create_connection("probe-a", params,
  "default")`, but Django 6.1's `CacheHandler.create_connection(alias)` takes only the alias
  (`django/core/cache/__init__.py:43-53`) and reads `CACHES` from settings. The tests
  construct `DatabaseCache(table, params)` directly — the same call the framework makes
  internally — which is the honest equivalent of "two independent connections from the same
  database-backed params".

**Tests: 1142 → 1149 (+7), none deleted.** `tests/test_settings.py` 36 → 40: the flavour
guard (`test_h1_prod_flavour_uses_a_shared_cache_backend` — asserts on the resolved `BACKEND`
string: prod → DatabaseCache with non-empty LOCATION, dev/test → LocMemCache), the override
guard (`test_h1_cache_backend_stays_env_overridable`), and two check tests that monkeypatch
`introspection.table_names` (the file is database-blind): LocMem is silent and needs no
database; DatabaseCache fires only when the table is absent. `tests/test_shared_auth.py` +3
with a subprocess helper (`_H1_FRESH_WORKER_CODE` / `_h1_run_fresh_worker`):
`test_H1_databasecache_shares_the_auth_budget_across_connections` (two DatabaseCache
connections share marker/counter/reset state),
`test_H1_locmemcache_lets_a_second_process_replay_a_spent_handoff` (the same shape **fails**
against LocMemCache across a real process boundary — the defect pinned; LocMemCache is
process-global, so an in-process "second worker" cannot show this), and
`test_H1_databasecache_marker_crosses_a_real_second_process` (the fix, observed across two
processes). `tests/test_migrations_baseline.py` gained the §4.4 migration-free note: the
cache table is deliberately outside the migration graph, and `azura_cache` is not
app-prefixed, so `test_every_application_table_exists` is unaffected (verified empirically).

**§6 demo (failing → passing).** Prod-flavour `manage.py check` **exit=1** with `azura.E001`
+ hint before `createcachetable` (`.tmp/p22_prod_check_no_table.log`); **exit=0** after
(`.tmp/p22_prod_check_with_table.log`). The demo created a real `azura_cache` table in the
scratch DB `azura_scratch` (192.168.2.25). Bare (dev-flavour) `manage.py check` still
exit=0, "no issues".

**Docs.** `docs/deployment.md`: new §5.2 "The cache must be shared" (names the
`uwsgi/uwsgi.ini:12` worker count explicitly, states the not-atomic-incr residual, and that
the two files must not drift apart); `createcachetable` inserted as §11 step 4 between
`migrate` and `collectstatic`, explicitly flagged **not** a migration and idempotent; the §4.3
env manifest row now carries the prod defaults. `docs/auth-flows.md` §6: the "budget is
per-worker" sentence replaced with the per-deployment scope + the incr residual; the refused
list's "shared cache backend" item marked delivered. `docs/api/shared.md:70`: the `login-otp`
row's Guard/Consequence now describe the closed S9 state with per-deployment scope.
`docs/ledger.md` §8 (new): the H1 row, status `fixed`, measured evidence, and the residual-risk
paragraph with the smallest real atomic increment.

**Gates (all re-run at the end).** `manage.py check` (dev) exit=0 · prod-flavour check
exit=0 (table present) · `makemigrations --check --dry-run` → "No changes detected" ·
targeted pytest (`test_settings.py` + `test_shared_auth.py`) **71 passed** · full suite
**1149 passed, 11 warnings in 115.05s** · `ruff check .` → All checks passed! ·
`ruff format --check .` → 158 files already formatted · `grep -rn createcachetable docs/`
→ 4 hits, exit=0. Not committed — awaiting the user's go-ahead.

