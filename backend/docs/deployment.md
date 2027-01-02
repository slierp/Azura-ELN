# Deployment

Phase 7 (prompts/19 §4). This is the operator-facing document: what to install, what to
set, what permissions to apply, and what was actually verified versus what is reasoned.

**Every claim marked *measured* was run in this repository on 2026-12-17. Every claim
marked *reasoned* is an argument from the source, not an observation** — chiefly because
uwsgi is not installed here (see §12).

---

## 1. What runs, and where

| Component | Process | Owned by |
|---|---|---|
| HTTP API | 4 uwsgi **workers** | uwsgi master |
| Recurring scheduler | 1 uwsgi **mule** (`scheduling.mule:run`) | uwsgi master |
| Manual schedule run | a **forked child** of whichever worker took `create-schedule` / `update-schedule` | that worker (orphaned if it dies — §5) |
| PostgreSQL | external | — |

The recurring scheduler is a **mule**, not a worker child. That single fact drives most of
the process-model decisions below.

---

## 2. Requirements

* Python **>= 3.13**; developed and CI-tested on **3.14.4**. The floor is declared in
  three places that must agree: `[tool.ruff] target-version = "py313"` in `pyproject.toml`
  (prompt 24 §3 — the syntax floor, not the host), the `ImproperlyConfigured` guard in
  `backend/settings/__init__.py` (prompt 24 §3.4 — a too-old server fails at startup with
  one readable message), and this line. The syntax floor is enforced by
  `tests/test_structure.py::test_multi_exception_handlers_carry_parentheses` and the CI
  step `ruff check --target-version py313 .` (prompt 24 §4).
  **What is NOT verified:** `requirements.txt` was pip-compiled with 3.14 and carries
  zero `python_version` markers, so "runs on 3.13" is a claim about *our* syntax, not
  evidence that the pinned wheels exist there. Verifying 3.13 end to end means
  recompiling the requirements in a 3.13 environment (prompt 24 §3 — the owner's call).
* PostgreSQL — engine `django.db.backends.postgresql` (the `_psycopg2` alias was removed
  in Django 6.0; `load_backend` still rewrites it, but the declared name is the modern one).
* `psycopg` (v3) — `scheduling/locks.py` imports it directly for the advisory lock.
* **uwsgi** — *not* in `requirements.txt` and *not* installed in this environment. See §12.

Install the Python side with:

```sh
python -m venv venv
venv/bin/pip install -r requirements.txt
```

`requirements.txt` is a compiled manifest; edit `requirements.in` and recompile.

---

## 3. Filesystem layout and permissions

`BASE_DIR` is the repository root (`backend/settings/base.py:33` —
`Path(__file__).resolve().parent.parent.parent`, three levels up because the settings
package sits one level deeper than the old flat file). Everything below hangs off it.

| Path | Purpose | Writable by the app user? |
|---|---|---|
| `<repo>/` (code) | application source | **NO** |
| `<repo>/files/` | `MEDIA_ROOT` | yes — uploads land here |
| `<repo>/files/profile_pictures/` | user pictures, served by an authenticated route | yes |
| `<repo>/files/backups/` | internal plaintext + Fernet-encrypted archives | yes, but **never over HTTP** (§9) |
| `<repo>/logs/` | `LOGS_DIR`, rotating `azura.log` | yes |
| `<repo>/staticfiles/` | `STATIC_ROOT`, the `collectstatic` target | served by the proxy, **not** by Django |
| `<repo>/backend/settings_local.py` | optional local overrides | **must not exist on the server** (§6) |

### 3.1 The code directory must NOT be writable by `uwsgi`

`uwsgi/uwsgi.ini` sets `uid = uwsgi` / `gid = uwsgi`, so uwsgi drops root before serving.
That is correct and must stay. The corollary is the part that is easy to get wrong:

> **The application directory must not be writable by the `uwsgi` user.**

Reasoning, stated plainly because prompts/19 §4 calls this out: if the serving process
can write its own source, then any file-read or upload vulnerability becomes **code
execution that survives a restart**. The prompt links this to the `tar.extractall()`
finding from prompt 06 — an archive restored into a writable tree is how a one-off breach
becomes a persistent one. Deploy code as `root` (or a build user) with mode `0755` /
`0644`, and give `uwsgi` read+execute only.

Required permissions:

```sh
chown -R root:root /home/uwsgi/backend
find /home/uwsgi/backend -type d -exec chmod 755 {} +
find /home/uwsgi/backend -type f -exec chmod 644 {} +

# The three directories the app must write:
chown -R uwsgi:uwsgi /home/uwsgi/backend/files /home/uwsgi/backend/logs
chmod 750 /home/uwsgi/backend/files /home/uwsgi/backend/logs
chmod 750 /home/uwsgi/backend/files/backups /home/uwsgi/backend/files/profile_pictures

# Secrets must not be world-readable:
chmod 600 /etc/azura/env        # wherever the environment file lives
```

---

## 4. Secrets — the environment manifest

72 `AZURA_*` variables are read across `backend/settings/*.py` and `backend/health.py`.
None has a hard-coded secret. The prod flavour **refuses to start** rather than default
insecurely (`backend/settings/prod.py:24-52`).

### 4.1 Mandatory in prod — the process will not boot without these

| Variable | Notes |
|---|---|
| `AZURA_SETTINGS_FLAVOUR` | `prod`. Selects the flavour in `backend/settings/__init__.py`. |
| `AZURA_ALLOWED_HOSTS` | Comma-separated. Empty → `ImproperlyConfigured`. Host-header protection was effectively off before (S2). |
| `AZURA_SECRET_KEY` | Generate with `python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"`. Must be ≥ 50 chars or `check --deploy` warns W009. |
| `AZURA_BACKUP_ENCRYPTION_KEY` | **An integer.** ⚠️ Supplying the value this deployment has *always* used. A fresh value makes every archive under `files/backups/` permanently unreadable — they are Fernet-decrypted with a key derived from the original integer (`base64.urlsafe_b64encode(key.to_bytes(32, "big"))`, `shared/backup.py::_fernet_key_bytes`). |
| `AZURA_DB_HOST` / `AZURA_DB_NAME` / `AZURA_DB_USER` / `AZURA_DB_PASSWORD` | `AZURA_DB_PORT` optional (empty = server default). |

### 4.2 Strongly recommended

| Variable | Default | Notes |
|---|---|---|
| `AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS` | — | What makes a backup-key rotation survivable. See `docs/backup-rotation.md` §2. |
| `AZURA_SECURE_PROXY_SSL_HEADER` | unset | Set to `"X-Forwarded-Proto,https"` **only** if something in front of uwsgi actually injects it, otherwise a client can spoof it. Without it, `SECURE_SSL_REDIRECT` bounces the proxy's plaintext hop in a loop. |
| `AZURA_EMAIL_HOST` / `_USER` / `_PASSWORD` / `_PORT` / `_USE_TLS` / `_USE_SSL` / `_TIMEOUT` | — | prod defaults to `smtp.EmailBackend`. Credentials come from the environment, never from a settings file. |
| `AZURA_CORS_ALLOWED_ORIGINS` | `[]` → same-origin only | Dev origins must not leak into a deployment. |

### 4.3 Tunables (defaults are sane)

`AZURA_SECURE_SSL_REDIRECT` (True), `AZURA_SECURE_HSTS_SECONDS` (31536000),
`AZURA_SECURE_HSTS_INCLUDE_SUBDOMAINS` (True), `AZURA_SECURE_HSTS_PRELOAD` (False — see §10),
`AZURA_X_FRAME_OPTIONS` (DENY), `AZURA_LOG_LEVEL` / `_APP` / `_FILE`,
`AZURA_LOG_FILE_MAX_BYTES` (5 MiB), `AZURA_LOG_FILE_BACKUP_COUNT` (5),
`AZURA_FILE_UPLOAD_MAX_MEMORY_SIZE` (1 MiB), `AZURA_DATA_UPLOAD_MAX_MEMORY_SIZE` (2 MiB),
`AZURA_PROFILE_PICTURE_MAX_UPLOAD_BYTES` (64 KiB),
`AZURA_PROFILE_PICTURE_MAX_IMAGE_PIXELS` (4 000 000),
`AZURA_PROFILE_PICTURE_MAX_SERVE_BYTES`, `AZURA_PROFILE_PICTURE_CACHE_MAX_AGE`,
`AZURA_CACHE_BACKEND` (prod default `django.core.cache.backends.db.DatabaseCache`, dev/test
`LocMemCache` — §5.2) / `_LOCATION` (prod default: table `azura_cache`, created by
`createcachetable`, §11 step 4) / `_TIMEOUT` (300), `AZURA_DEFAULT_TIMEZONE`,
`AZURA_HEALTH_CHECK_STATEMENT_TIMEOUT_MS` (100 — the cap on the `/healthz` probe's statement;
`0` disables the bound, see §8),
`AZURA_DEFAULT_FROM_EMAIL`, `AZURA_SERVER_EMAIL`, `AZURA_ADMIN_EMAIL`,
`AZURA_CONTACT_FORM_EMAIL`, `AZURA_CONTACT_FORM_REPLY`, `AZURA_DOMAIN`, `AZURA_HOME`,
`AZURA_RESET`, `AZURA_COOKIE_VALUE` / `_ADMIN` / `_STAFF`,
`AZURA_AUTH_*` (cookie ages, handoff salt/max-age, OTP limits, login-failure limit,
attempt window, single-use reset tokens, cookie secure flag),
`AZURA_NODE_ID`, `AZURA_DELAY_SEED`, `AZURA_SCHEDULER_RESOURCE_ORDER`,
`AZURA_BACKUP_ALLOW_LEGACY_PICKLE`, `AZURA_BACKUP_MAX_UNCOMPENDED_BYTES`,
`AZURA_BACKUP_STATUS_INCLUDES_STATE`, `AZURA_TEST_DB_NAME` (test flavour only).

The authoritative list with every default is `tests/test_settings.py::ENV_VAR_DOC`;
`test_env_var_documentation_does_not_drift` fails if a variable is added to settings but
not documented there.

### 4.4 `settings_local.py` is NOT needed on the server

`backend/settings_local.py` is gitignored (`git check-ignore` confirms
`.gitignore:16`) and every flavour re-imports it last inside a `try/except ImportError`
(`prod.py:104-107`). **A server that has it is a server carrying a developer's secrets.**
Verify before deploying:

```sh
test -f backend/settings_local.py && echo "REMOVE IT" || echo "absent - good"
```

This matters concretely: on the development machine the local file sets a
`django-insecure-`-prefixed `SECRET_KEY` (`settings_local.py:12`), and because prod.py
imports it *last*, that key wins over `AZURA_SECRET_KEY`. That is the entire cause of the
W009 warning in §10.

---

## 5. Process model

`uwsgi/uwsgi.ini`, reviewed in Phase 7. The only functional change is `max-requests`.

| Setting | Value | Why |
|---|---|---|
| `master` | `true` | Required to supervise workers and the mule. |
| `processes` | `4` | Worker pool. |
| `threads` | `1` | With `enable-threads = True` and `thunder-lock = True`. |
| `harakiri` | `1800` | **Unchanged.** 30 minutes is unusually permissive; it is inherited, not chosen here. A stuck worker holds a connection for half an hour. Lowering it is an operator decision because `get-schedule-data` on a large schedule may legitimately be slow. Note the scheduler *child* is not a request, so harakiri never reaches it. |
| `max-requests` | `5000` | **Added.** Was absent, so workers never recycled and leaked memory until the next deploy. |
| `max-requests-delta` | `500` | **Added.** Staggers the four workers so they do not all recycle at once and drop capacity together. |
| `mule` | `scheduling.mule:run` | The recurring scheduler. |
| `uid` / `gid` | `uwsgi` | Drops root. See §3.1. |
| `http-socket` | `127.0.0.1:8000` | Loopback only — must sit behind a TLS-terminating proxy. |
| `die-on-term` | `True` | Mules stop on SIGTERM; `scheduling/mule.py:262-277` installs a handler that stops the forked child cooperatively first. |

### 5.1 Can `max-requests` orphan a scheduler child?

prompts/19 §4 asks this directly. The answer has two parts.

**The recurring scheduler: no.** It is a **mule**. `max-requests` applies to the *worker*
pool only; mules are spawned and governed by the master and are never recycled by it.
Worker recycling cannot orphan the recurring scheduler. This is the load-bearing fact.

**A manual schedule run: yes, it can be orphaned — and that is survivable.**
`create-schedule` / `update-schedule` fork a `WorkerProcess` / `UpdateProcess` child *from
a worker* (`scheduling/views.py:170-196` keeps module-level `_worker_singleton` /
`_updater_singleton`). Recycling such a worker reparents the child to PID 1 and it keeps
running.

The advisory-lock design already covers process death. `scheduling/locks.py` takes a
PostgreSQL **session-level** `pg_try_advisory_lock(741001)` on a **dedicated psycopg
connection opened by the child after the fork**, and its docstring states the property:

> "Session-level advisory locks release themselves when the holding connection dies: a
> `--harakiri` kill, an OOM or a crash leaves **no stale lock** to clear, which a lock
> *table* row would."

A `max-requests` recycle is the same class of event as a harakiri kill, and the design was
built for it:

* the orphan keeps its lock, so mutual exclusion is preserved;
* the orphan finishes, releases, and is reaped by PID 1 — no stale lock, no leak;
* the replacement worker's `_worker_singleton` is fresh, so its `is_alive()` reports False
  while the orphan still runs. The views do not rely on that: they also call
  `scheduler_run_in_progress()`, which probes the database and is the authority (fail-open
  probe, fail-closed child acquisition). A recycled worker still cannot start a concurrent run.

**Residual risk, stated honestly:** the orphan is invisible to the new worker, so
`worker.is_alive()` under-reports. The DB probe compensates. An operator watching only
process lists will see a scheduler child with no parent — that is expected, not a fault.

### 5.2 The cache must be shared (prompts/22, H1)

The cache is not optional decoration: it carries **cross-process auth state** — the
one-attempt 2FA handoff marker, the OTP attempt counter behind `AUTH_OTP_MAX_ATTEMPTS`,
and the single-use password-reset marker (`shared/utils.py`). Because `uwsgi/uwsgi.ini:12`
runs `processes = 4`, a per-process cache silently quarters every one of those controls:
a spent handoff token is redeemable against the other three workers, and the effective OTP
ceiling is 4× the configured value. That was the state until prompts/22 (finding H1).

The `prod` flavour therefore resolves `CACHES` to Django's `DatabaseCache`
(`backend/settings/prod.py`), which puts that state in the database so all four workers
share ONE budget. `dev` and `test` keep `LocMemCache` on purpose (one process each;
requiring a cache table for `runserver` or pytest is a downgrade with no security upside).
`AZURA_CACHE_BACKEND` / `_LOCATION` / `_TIMEOUT` stay env-overridable, so an operator who
runs Redis needs no code change.

Two operational facts follow:

* The cache table (`azura_cache` by default) is created by `manage.py createcachetable`
  (§11 step 4), **not** by `migrate` — `migrate` will never create it. Forgetting that step
  makes `manage.py check` fail with `azura.E001` (`backend/checks.py`) instead of 500-ing
  on `login-otp`.
* `DatabaseCache.incr` is **not atomic** — it inherits `BaseCache.incr`, a get-then-set
  (measured in prompts/22 §2.4). The shared OTP counter can under-count under concurrent
  attempts against the same subject; it can never fabricate attempts or lock out a
  legitimate user. A real atomic increment (row lock, or
  `INSERT ... ON CONFLICT DO UPDATE ... RETURNING`) is an operator decision and is not
  built here — see `docs/ledger.md` §8.

The requirement is tied to the worker count: `uwsgi/uwsgi.ini:12` and this section must not
drift apart silently. If `processes` ever drops to `1` the analysis changes (a single process
cannot diverge, so `DatabaseCache` becomes overhead rather than a requirement); if it rises,
the same one-budget-per-deployment logic applies with more force. Either way, revisit this
section before redeploying.

### 5.3 The `multiprocessing` start method is pinned to `fork`

Every child this project starts — the scheduler worker (`WorkerProcess`), the schedule
updater (`UpdateProcess`) and the backup restore worker (`BackupRestoreProcess`) — is a
`multiprocessing.Process` subclass written for `fork`: the child inherits the parent's loaded
Django app registry and opens its own database connections.

Python 3.14 made `forkserver` the default on Linux, and forkserver (like `spawn`) **pickles**
the process object and re-imports its module in a cold child. `scheduling/utils.py` imports
models at module level, so the import raises `AppRegistryNotReady` while the child is still
being unpickled — before `run()` can call `django.setup()`. `create-schedule` answers 200 with
nothing scheduled (the view only calls `start()`). Measured 02/Jan/2027; runbook
`docs/oncall.md` §4.7.

`shared/mp_start.py::ensure_fork_start_method()` therefore pins the interpreter back to `fork`:
once per process in `SharedConfig.ready()`, and again immediately before each `start()`. The
container additionally pins it at interpreter start-up (`docker/lib/sitecustomize.py` on
`PYTHONPATH`), which the ini cannot do — uwsgi's `import =` option never executes a module in
that build.

`fork` is not a preference here, it is the only method that can work under uwsgi: both
`spawn` and `forkserver` bootstrap by re-executing `sys.executable`, which in an uwsgi process
is the **uwsgi binary** (`/opt/azura/venv/bin/uwsgi: invalid option -- 'B'`). Do not "modernise"
the start method without replacing all three process classes with a Django-free child entry
point. `python -W error` runs will show Python's multi-threaded-`fork()` DeprecationWarning;
that warning predates 3.14 and the project accepts it.

---

## 6. Static and media

* `STATIC_URL = "/static/"`, `STATIC_ROOT = <repo>/staticfiles`.
* `MEDIA_ROOT = <repo>/files`, `MEDIA_URL = "files/"` — the **relative** form is frozen by
  contract (`prompts/02` §3, pinned by
  `tests/test_settings.py::test_media_url_relative_and_template_lookup_untouched`). Django
  rewrites it to `/files/` on *read*; the source literal is what the test pins.
* **`MEDIA_ROOT` is not served directly.** `backend/urls.py` contains no `static()` helper
  and no `document_root`; `backend/wsgi.py` is a plain `get_wsgi_application()` with no
  `StaticFilesHandler`. The only file-serving route in the whole URLconf is
  `api/files/profile_pictures/<str:path>`, which is authenticated and containment-checked.
* `collectstatic` works — *measured*: 27 files collected (all DRF's own assets; the project
  ships no static files of its own).

```sh
venv/bin/python manage.py collectstatic --noinput
```

The proxy must serve `/static/` from `STATIC_ROOT` and must **not** alias `/files/` to
`MEDIA_ROOT`. See §9 for the proof that backups are unreachable.

---

## 7. Logs

Django's `LOGGING` (`backend/settings/base.py:344-400`) provides a `console`
`StreamHandler` and a `rotating_file` `RotatingFileHandler` at `<repo>/logs/azura.log`
(`maxBytes` 5 MiB via `AZURA_LOG_FILE_MAX_BYTES`, `backupCount` 5 via
`AZURA_LOG_FILE_BACKUP_COUNT`), root at `INFO`, `django.request` at `ERROR`, and an
explicit `azura` logger.

Format is `%(asctime)s %(levelname)s %(name)s %(process)d %(message)s` — **no credentials
are formatted into log records** (prompts/05 §3.8). The scheduler logs to
`azura.scheduling`; the health probe to `azura.health`.

### 7.1 The uwsgi logging gap — read this

`uwsgi/uwsgi.ini` sets `disable-logging = True`. That silences **uwsgi's own** logger;
Django's rotating `azura.log` is unaffected. The consequence:

> uwsgi's stderr — worker crashes, mule respawns, harakiri kills — goes **nowhere** unless
> the service manager captures it.

That stderr is the *only* place a dead scheduler mule is visible, and a dead mule is
exactly the silent failure `docs/schedule-jobs.md` §1.2 Q2 warns about. It has already
happened once: a bad `apscheduler.exceptions` import killed the mule at startup and the
recurring update never fired. **The systemd unit must journal stderr:**

```ini
[Service]
User=uwsgi
WorkingDirectory=/home/uwsgi/backend
EnvironmentFile=/etc/azura/env
ExecStart=/home/uwsgi/backend/venv/bin/uwsgi --ini /home/uwsgi/backend/uwsgi/uwsgi.ini
StandardOutput=journal
StandardError=journal
Restart=on-failure
```

Confirm rotation after a deploy:

```sh
ls -l /home/uwsgi/backend/logs/          # azura.log plus azura.log.1 .. .5
```

If `logs/azura.log` does not exist, `LOGS_DIR` fell back to `None` because the app user
could not create the directory — logging is silently console-only. Fix the §3.1 permissions.

---

## 8. Health — `GET /healthz`

**This endpoint is ADDED in Phase 7.** It did not exist before. prompts/19 §4 asks for it
and notes it is additive, so it is called out here explicitly: **nothing an existing client
sees changes.**

It is mounted at the **root** of the URLconf, deliberately *not* under `api/`. The `/api/`
prefix is the frozen contract (`docs/api/*.md` plus the contract tests); adding a path
there would mean editing that contract. `/healthz` sits beside it.

| Property | Behaviour |
|---|---|
| Verb | `GET` only. `require_GET` answers every other verb with **405** before the view runs, so the endpoint cannot be used to load the database by accident. |
| Success | `200 {"status": "ok"}` |
| Failure | `503 {"status": "unavailable"}` |
| Read-only | The only statement that touches anything is `SELECT 1` on an already-open connection. No writes, no second connection, no model queries, no filesystem, no scheduler. |
| Bounded | that statement is capped by `HEALTH_CHECK_STATEMENT_TIMEOUT_MS` (`AZURA_HEALTH_CHECK_STATEMENT_TIMEOUT_MS`, default **100 ms**), and the cap is put back afterwards. Without it the probe is just another request that never answers, and the only thing that would ever reap it is uwsgi's `harakiri = 1800` — ninety seconds of a load balancer still sending traffic to an instance that cannot read. A `0` turns the bound off. |
| Non-leaking | A `DatabaseError` returns the fixed body above. The host, port, user and driver message go to the server log via `logger.exception` — an unauthenticated probe response must not be a map of the backend. |
| Non-caching | `Cache-Control: no-store`, so a proxy cannot keep reporting healthy while the database is down — the exact failure the probe exists to surface. |

```sh
curl -i http://127.0.0.1:8000/healthz
```

Wire it into the load balancer or systemd watchdog, and set the cap **below the watchdog's own
probe timeout, with a margin** — the point of the bound is that the probe gives up and reports,
rather than the watchdog giving up silently.

The bound is bracketed, not assumed: the probe reads the session's existing `statement_timeout`,
narrows it for the `SELECT 1`, and restores **the value it found** (not the server default, which
would quietly un-configure a database whose operator set a global timeout, or one some other layer
had narrowed). It uses `current_setting()` / `set_config()` rather than `SET` precisely because
those are function calls and so take bind parameters; PostgreSQL's own `SET` grammar does not,
which would have left string-interpolated SQL as the only option. The restore sits in a `finally`,
so a cancelled probe cannot leave a narrowed timeout on a pooled connection.

It bounds the **statement**, not the connection attempt. Dialing an unreachable host is bounded by
PostgreSQL's `connect_timeout`, a `DATABASES` option that is deliberately not set here: how the
production database is dialed is a deployment decision, and changing it now would apply to every
query in the app, not to the probe.

Guarded by `tests/test_healthz.py` (14 tests): root-not-`/api/` registration, 200 on a
reachable DB, 405 for post/put/patch/delete, `no-store`, 503 with a connection string planted
in the driver error and none of it reaching the body, the statement budget (one data statement,
`SELECT 1`), the exact cap-then-probe-then-restore ordering **with a planted prior value asserted
to come back**, the restore on a probe that fails, that the cap really cancels a slow statement
(`SELECT pg_sleep(5)` dies in milliseconds, and as a `DatabaseError`, so it becomes a 503 and not
a 500), that `0` disables the bound, a parametrised 503 for `OperationalError` / `ProgrammingError`
/ `InterfaceError` with the connection asserted usable afterwards, and the negative that a
non-database exception propagates instead of becoming a 503.

The handler catches `django.db.utils.Error`, the base class every Django database failure descends
from, so psycopg's failures all become the documented 503 — including `InterfaceError`, which sits
outside the narrower `DatabaseError` subtree and would be missed by a handler catching only that.
`tests/test_healthz.py::test_healthz_answers_503_for_every_database_error_class` pins the claim
per class and `test_healthz_does_not_swallow_non_database_exceptions` pins the negative, so the
dead finding that `/healthz` "misses psycopg errors" stays dead (hand it to prompt 27 for the ledger).

---

## 9. Proof that `backend/files/backups/` is unreachable over HTTP

prompts/19 §4: **"Test that last one against a running server; do not assume it."**

A live Django dev server was started on `127.0.0.1:8931` with sentinel files planted in
the media tree, and every plausible path was requested. Sentinel content:
`SENTINEL-BACKUP-SECRET-DO-NOT-SERVE`. **Measured results:**

| Request | Status | Sentinel in body? |
|---|---|---|
| `/healthz` | 200 | no |
| `/files/backups/int_bu_users.json` | **404** | no |
| `/files/backups/` | **404** | no |
| `/files/` | **404** | no |
| `/api/files/backups/int_bu_users.json` | **404** | no |
| `/api/files/profile_pictures/owner@example.com.jpg` | **401** | no |
| `/api/files/profile_pictures/..%2f..2fbackups%2fint_bu_users.json` | **404** | no |
| `/api/files/profile_pictures/../../backups/int_bu_users.json` | **404** | no |
| `/static/../../../files/backups/int_bu_users.json` | 500 | no |
| `/files/profile_pictures/owner@example.com.jpg` | **404** | no |

**No sentinel appeared in any response body.**

Two notes on the rows that are not 404:

* **The 500 is the protection firing, not a leak.** It is
  `django.core.exceptions.SuspiciousFileOperation: The joined path (.../files/backups/int_bu_users.json)
  is located outside of the base path component (.../rest_framework/static)`, raised by
  `safe_join` inside `django.contrib.staticfiles`. The traversal was *refused*; the body
  was 59 bytes and contained no sentinel.
* **That handler does not exist in production anyway.** It is
  `staticfiles.handlers.StaticFilesHandler`, installed by `runserver` only.
  `backend/wsgi.py` is a plain `get_wsgi_application()` with no static handler, so under
  uwsgi `/static/` never reaches Django at all — the proxy serves it from `STATIC_ROOT`.

The profile-picture route answers **401** unauthenticated, which is correct: it is a
contract-frozen route that serves user pictures to authenticated users, and Phase 3d
replaced the old behaviour (which returned 200 for a symlink pointing at
`MEDIA_ROOT/backups/`) with a containment check.

### 9.1 The regression guard

The live probe was a one-off. `tests/test_media_exposure.py` (11 tests) re-asserts it in
the suite so a future `urlpatterns` edit that mounts `MEDIA_ROOT` — the one-line change
that would turn every encrypted backup archive into a public download — fails CI instead
of shipping. It checks that no backup path resolves, that `backend/urls.py` mentions no
`document_root` / `MEDIA_ROOT`, that exactly one route exists under the `files/` prefix,
that `STATIC_ROOT` and `MEDIA_ROOT` do not overlap, and that `files/backups/` is gitignored.

```sh
venv/bin/python -m pytest tests/test_media_exposure.py tests/test_healthz.py -q
```

---

## 10. `check --deploy`

The command in prompts/19 §4 as written **does not work on this repository**:

```sh
DJANGO_SETTINGS_MODULE=backend.settings.prod manage.py check --deploy
# ImproperlyConfigured: AZURA_ALLOWED_HOSTS must list the host names ...
```

Two corrections are needed. `AZURA_SETTINGS_FLAVOUR` (not `DJANGO_SETTINGS_MODULE`) selects
the flavour in `backend/settings/__init__.py`, and `AZURA_BACKUP_ENCRYPTION_KEY` must parse
as an **integer** (`base.py:82` — `int(env(...))`). The working invocation:

```sh
AZURA_SETTINGS_FLAVOUR=prod \
AZURA_ALLOWED_HOSTS=azura.example.com \
AZURA_SECRET_KEY="$(venv/bin/python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())')" \
AZURA_BACKUP_ENCRYPTION_KEY=<the deployment's integer> \
venv/bin/python manage.py check --deploy
```

**Measured: exit 0**, with two warnings. Neither is silenced; both are justified here as
prompts/19 §4 requires.

| Warning | Justification |
|---|---|
| **W009** — SECRET_KEY under 50 chars / fewer than 5 unique chars / `django-insecure-` prefix | **An artifact of this development checkout, not a deployment defect.** `backend/settings_local.py:12` sets a `django-insecure-`-prefixed key (measured: 66 chars, 36 unique, prefix `django-insecure-` = True), and because every flavour re-imports `settings_local` *last* (`prod.py:104-107`), that key wins over `AZURA_SECRET_KEY`. The file is gitignored (`.gitignore:16`), so **it does not exist on a server** and the real `AZURA_SECRET_KEY` applies. **Measured:** with `settings_local.py` moved aside and a freshly generated key, the same check reports **exit 0 with W021 only** — W009 is gone. (The file was restored afterwards and `diff` confirms it is byte-identical.) |
| **W021** — `SECURE_HSTS_PRELOAD` not True | **Deliberate, and documented in the source.** `prod.py:76-78`: *"W021 will still warn about this in a prod check, ON PURPOSE: preload submission is a hard-to-undo commitment for every subdomain, so it stays an operator decision."* Submitting to the browser preload list means every subdomain is forced to HTTPS for years, including ones that may never serve HTTPS. It defaults to `False` and is overridable with `AZURA_SECURE_HSTS_PRELOAD=True` once the operator has made that commitment consciously. |

**No warning was silenced.** There is no `SILENCED_SYSTEM_CHECKS` entry anywhere in the
settings modules.

---

## 11. Deploy procedure

```sh
# 0. As root / build user - NOT as uwsgi. See §3.1.
git pull
chown -R root:root /home/uwsgi/backend

# 1. Dependencies
venv/bin/pip install -r requirements.txt

# 2. Environment - confirm settings_local.py is absent (§4.4)
test -f backend/settings_local.py && echo "REMOVE IT" || echo "absent - good"

# 3. Migrations. .gitignore no longer excludes migrations/, so these are real source.
venv/bin/python manage.py migrate --check --dry-run   # must report no changes
venv/bin/python manage.py migrate

# 4. Cache table (prompts/22, §5.2). This is NOT a migration - `migrate` will never
#    create it. The prod cache is DatabaseCache; without this table every cache
#    operation raises and login-otp 500s. Idempotent: re-running reports "already
#    exists". A forgotten step fails `manage.py check` (step 6) with azura.E001.
venv/bin/python manage.py createcachetable

# 5. Static
venv/bin/python manage.py collectstatic --noinput

# 6. Checks
AZURA_SETTINGS_FLAVOUR=prod ... venv/bin/python manage.py check --deploy

# 7. Restart. SIGTERM, so the mule's handler runs and stops its child cooperatively.
sudo systemctl restart azura

# 8. Verify
curl -i http://127.0.0.1:8000/healthz          # expect 200 {"status":"ok"}
sudo journalctl -u azura -n 50                 # expect no mule respawn loop (§7.1)
ls -l /home/uwsgi/backend/logs/                # expect azura.log to exist (§7)
```

**Never generate a new `AZURA_BACKUP_ENCRYPTION_KEY`.** It is not a secret you rotate
lightly: every archive under `files/backups/` is Fernet-decrypted with a key derived from
it, and a new value makes them permanently unreadable. Rotation is a documented,
multi-version procedure — `docs/backup-rotation.md` §2, via
`AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS`.

---

## 12. Known gaps

Recorded honestly rather than papered over.

| Gap | Detail |
|---|---|
| **uwsgi is not declared** | `uwsgi` is not in `requirements.txt` / `requirements.in` and is not installed in this environment. A fresh server cannot reproduce the runtime from the manifest alone. uwsgi is a C-built WSGI server usually installed outside the app venv, so this may be intentional — but it is not written down anywhere, and `home = /home/uwsgi/backend/venv` in `uwsgi.ini` implies a dedicated venv that no document describes. **Recommendation:** record the uwsgi version and install method in this file, or add it to a separate `requirements-deploy.txt`. |
| **uwsgi config unverified against a live uwsgi** | No uwsgi binary exists here, so `max-requests`, `max-requests-delta` and the ini syntax were **not** exercised. The reasoning in §5 is from the source and the lock design, not observation. Validate on a staging host before trusting it. |
| **`harakiri = 1800`** | Inherited, 30 minutes. Flagged in §5 as an operator decision, not changed. |
| **uwsgi stderr unjournaled by default** | `disable-logging = True` plus no `logto` means worker/mule crashes vanish unless systemd journals them (§7.1). The unit file in that section is a recommendation, not something verified against a real unit. |
| **Proxy configuration not in this repository** | The nginx/caddy config that terminates TLS, serves `/static/`, proxies to `127.0.0.1:8000` and must *not* alias `/files/` is not tracked here. §9's proof covers Django's own routing; it does not cover a misconfigured proxy. **This is the single biggest untested surface in the deployment.** |
| **10 `RemovedInDjango2028Warning`s** | Flat `EMAIL_*` settings in `backend/settings/base.py` are deprecated in favour of `MAILERS`. Deferred; recorded for `docs/ledger.md`. |