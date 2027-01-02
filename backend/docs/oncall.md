# On-call runbook

For the operator who gets the pager. This file answers **"what is broken right now, and what
do I do about it"** — not how the system is built.

* Architecture and the full environment manifest: `docs/deployment.md`
* Scheduler job semantics and defect history: `docs/schedule-jobs.md`
* Endpoint contract, incl. every refusal string: `docs/api/scheduling.md`
* Backup key rotation: `docs/backup-rotation.md`
* Known, accepted gaps: `docs/deployment.md` §12 and `docs/ledger.md`

---

## 1. First five minutes

Run these three, in this order. They tell you which half of the system is broken.

```sh
# 1. Is the process serving at all?
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/healthz

# 2. Is Django happy with its own configuration?
cd /home/uwsgi/backend && AZURA_SETTINGS_FLAVOUR=prod \
  venv/bin/python manage.py check --deploy

# 3. Is the log recording anything?
tail -n 50 /home/uwsgi/backend/logs/azura.log
```

> **No `curl` on some hosts.** Use Python instead — this is what the deployment proof used:
> ```sh
> venv/bin/python -c "import http.client;c=http.client.HTTPConnection('127.0.0.1',8000,timeout=5);c.request('GET','/healthz');r=c.getresponse();print(r.status,r.read())"
> ```

| `/healthz` says | The process is | Go to |
|---|---|---|
| `200 {"status": "ok"}` | alive and can reach the database | §4 (scheduler) or §5 (incidents) |
| `503 {"status": "unavailable"}` | alive, **database unreachable or too slow to answer the probe** | §2.1, §2.2 |
| connection refused / timeout | **uwsgi is not serving** | §3 |
| `405` | you used a verb other than GET | §2 |

`/healthz` is **additive** — it was added in Phase 7 and did not exist before. It is mounted
at the **root**, deliberately *not* under `/api/`, because `/api/` is the frozen contract.
Do not "fix" that by moving it.

---

## 2. `GET /healthz`

| Property | Behaviour |
|---|---|
| Verb | `GET` only. `require_GET` answers **405** before the view runs. |
| Success | `200 {"status": "ok"}` |
| Failure | `503 {"status": "unavailable"}` |
| Caching | `Cache-Control: no-store` — a proxy must not cache this |
| Cost | one `SELECT 1` on an already-open connection, bracketed by the pair of statements that bounds the session's `statement_timeout` and puts it back. Four statements, all `SELECT`. No writes, no second connection, no model queries, no filesystem, no scheduler. |
| Bounded | the probe's statement is capped at `AZURA_HEALTH_CHECK_STATEMENT_TIMEOUT_MS` (default **100 ms**), so a wedged database answers **unhealthy** instead of hanging until uwsgi's `harakiri = 1800` kills the worker a minute and a half later. The cap is restored to the value the session had before it, so it never outlives the probe (§2.2). |
| Leaks | nothing. The driver's message, host and port stay in the log. |

Because it is `no-store` and unauthenticated, it is safe to point a load balancer or systemd
watchdog at it directly. Set the cap below your watchdog's own probe timeout, with a margin —
the point is that the *probe* gives up and reports, not that the watchdog gives up silently.

**It only measures the database.** A `200` means "this instance can serve a request and reach
PostgreSQL". It does **not** mean the scheduler is alive, that migrations are applied, or
that the mule is running. See §4.

### 2.1 `/healthz` returns 503

The instance is up; the database either could not be reached or could not answer the probe
inside the cap.

```sh
# Find the real error - it is logged, never returned.
grep 'health event=database_unreachable' /home/uwsgi/backend/logs/azura.log | tail -n 5
```

The traceback beside that line is the driver's actual complaint (auth failure, connection
refused, too many connections, `canceling statement due to statement timeout`). Then check
PostgreSQL itself. **Do not restart uwsgi** — that will not fix a database outage and will drop
in-flight requests.

A `SELECT * FROM no_such_table`-class error and a cancellation are both `DatabaseError`s and so
both produce the same 503 body. The traceback tells them apart, and the difference matters: one
is "not reachable", the other is "reachable and too slow" (§2.2).

Note this is *not* the same failure as `get-schedule-creation-settings` returning an empty
settings payload: a **missing settings row** is tolerated and returns empty, while a
**database outage** propagates as a 500. Different causes, similar-looking symptom.

### 2.2 The 503 is a timeout, not an outage

If the traceback says `canceling statement due to statement timeout`, PostgreSQL is alive and
answering — just not within 100 ms. That is a slow or wedged database, and it is still the right
answer for a load balancer: this instance cannot reliably serve traffic right now.

```sh
# `dbshell` opens a psql session configured by the production settings - no DSN to keep in
# sync with them. Then look at what is holding the database:
venv/bin/python manage.py dbshell
```

```sql
SELECT pid, state, wait_event_type, wait_event,
       now() - query_start AS running, left(query, 80) AS query
FROM pg_stat_activity
WHERE state <> 'idle'
ORDER BY running DESC NULLS LAST;
```

Two follow-ups, in order of preference:

* **Fix the slowness.** Long-running reports, a vacuum, a lock queue and connection exhaustion
  all show up in that query. The probe is the symptom, not the problem.
* **Raise the cap** only if the probe is crying wolf on a healthy-but-slow database: set
  `AZURA_HEALTH_CHECK_STATEMENT_TIMEOUT_MS` (env, or in `settings_local.py`) to something below
  your watchdog's timeout. It is a measurement threshold, not a tuning knob for the database.

A third line to know about, `health event=statement_timeout_restore_failed`, means the probe
could not put the session's timeout back after the probe failed. It only happens when the
connection itself is unusable — Django discards such a connection on its next use — and it is
logged beside the real failure, not instead of it.


---

## 3. uwsgi is not serving

```sh
systemctl status azura          # or whatever the unit is called
journalctl -u azura -n 100 --no-pager
```

**If the journal is empty, that is the first bug to fix, not a dead end.**
`uwsgi/uwsgi.ini` sets `disable-logging = True`, which silences *uwsgi's own* logger. Django's
rotating `azura.log` is unaffected, but uwsgi's **stderr** — worker crashes, mule respawns,
harakiri kills — goes **nowhere** unless the service manager captures it:

```ini
StandardOutput=journal
StandardError=journal
Restart=on-failure
```

That stderr is the *only* place a dead scheduler mule is visible, and a dead mule is exactly
the silent failure `docs/schedule-jobs.md` §1.2 warns about. It has already happened once: a
bad `apscheduler.exceptions` import killed the mule at startup and the recurring update never
fired, with nothing in `azura.log` to show it.

### 3.1 Workers are being recycled — is that normal?

Yes. `max-requests = 5000` with `max-requests-delta = 500` was added in Phase 7 to bound
worker memory. Workers die after ~5000 requests, staggered so they do not all die at once.
A steady trickle of worker respawns in the journal is **expected**, not an incident.

What is *not* expected: respawns far more often than ~5000 requests' worth, which points at
harakiri or OOM.

### 3.2 `check --deploy` warnings

`check --deploy` will report **W021 (`SECURE_HSTS_PRELOAD`)**. This is **deliberate and
accepted** — HSTS preload requires a decision the operator makes, not one the application
makes. Do not "fix" it by adding `SECURE_HSTS_PRELOAD` without that decision.

If you see **W009** (secret key too short / insecure), that is a **development artifact**, not
a production problem: `backend/settings_local.py` sets a `django-insecure-` key and *every*
flavour re-imports it **last**, so it beats `AZURA_SECRET_KEY`. On a server, `settings_local.py`
must be **absent** (`docs/deployment.md` §4.4). Confirm:

```sh
ls -l /home/uwsgi/backend/backend/settings_local.py   # must be: No such file
```

### 3.3 `manage.py check --deploy` refuses to run

Two traps, both measured:

* The settings flavour is selected by **`AZURA_SETTINGS_FLAVOUR`**, *not* by
  `DJANGO_SETTINGS_MODULE`. The command as written in some older notes does not work here.
* **`AZURA_BACKUP_ENCRYPTION_KEY` must parse as an integer.** A non-numeric value aborts
  startup before any check runs.

---

## 4. The scheduler

`/healthz` says nothing about this. Check it separately.

### 4.1 Is a run in progress?

```sql
SELECT pg_locks.pid, pg_locks.objid
FROM pg_locks
WHERE locktype = 'advisory' AND objid = 741001;
```

Advisory lock **741001** is the single authority for "a scheduling run holds the
deployment". It is **session-level**, so:

* If the holder's connection died (harakiri, OOM, crash, deploy), PostgreSQL drops the lock
  **automatically**. There is nothing to clean up.
* **Never** try to release it manually with `pg_advisory_unlock` from another session — you
  do not hold it, and you will get an error or, worse, unlock someone else's run.
* If the query above returns a row and no run is visibly working, the holder is likely an
  orphaned child reparented to PID 1. Find it and kill it; the lock then self-releases:

```sh
ps -o pid,ppid,etime,cmd -C python | grep -v grep
sudo kill <pid>          # the lock releases when the connection dies
```

### 4.2 "Work on schedule is already ongoing!"

The user tried to start a run while one is in progress. This is **correct behaviour**, not a
bug. Two routes produce it, with different wording:

| Route | Message |
|---|---|
| `create-schedule`, `update-schedule` | `"Work on schedule is already ongoing!"` |
| `clear-schedule` | `"Work on schedule is ongoing!"` (note: **"a"**, not "already") |

If users report this and **no run is actually happening**, go to §4.1 — a stuck holder is the
usual cause.

### 4.3 `stop-signal-scheduling` returns 200 but the run continues

**A 200 is not evidence the run stopped.** The stop signal is an `mp.Event` inherited by the
fork, so it only reaches a child that *this* uwsgi worker started. With multiple workers, a
run begun in another worker cannot be signalled from here.

```sh
# Did the stop actually land? This row is written by WorkerProcess.shutdown(),
# NOT by the view. Its absence means the stop never reached anything.
grep 'Scheduler stop signal received' /home/uwsgi/backend/logs/azura.log | tail -n 3
```

If it did not land, kill the child (§4.1). The lock self-releases; no manual cleanup needed.

### 4.4 The recurring update never fires

Symptom: `enable` is set in the admin, days are selected, nothing happens. Check in this order:

1. **Is the mule alive?** Only visible in the uwsgi journal (§3), not in `azura.log`.
2. **`week_days == 0`?** The model default. An admin who flips `enable` without picking days
   gets *nothing*. The mule logs
   `"recurring update enabled with week_days=0; no days selected - skipping"`.
3. **`week_days > 127`?** Out of range; logged at ERROR as
   `"recurring update week_days=... is out of range (0-127) - skipping"`. Valid range is
   **0-127 inclusive**.
4. **Was `edit-recurring-update` even called?** That route only *writes row 1* of
   `RecurringAutomaticUpdate`. The mule re-checks it roughly **every three hours**
   (`time.sleep(10800)`). A 200 means *"recorded"*, not *"scheduled"* — give it up to three
   hours before calling it broken.
5. **Did a cycle fail?** The mule catches `Exception` and continues, logging
   `"mule check_updates failed; continuing"`. A database outage during a cycle is survivable
   but invisible until you grep for it.

### 4.5 `Skipped: another scheduling run holds the scheduler lock`

This is `SKIPPED_RUN_MESSAGE` from `scheduling/locks.py`. The child **fail-closed**: if the
lock cannot be acquired *or the database cannot be reached*, no run happens. That is the
designed behaviour and it is safe — it is the *view* probe that is fail-open, so a transient
database blip degrades to "start the child" and the child's own lock decides.

If you see this repeatedly with no concurrent run, suspect a leaked holder (§4.1).

### 4.6 The iCal feed is silently off

`/api/ical-feed` denies **every** request when `Globals.ical_password` is empty (the column
default) or the `Globals` row is missing. This is fail-closed and deliberate, but it is
**server-side only** — the client just gets a 404, and `get-schedule-creation-settings`
deliberately does not report it (a client-visible warning would be a response-shape change).

```sh
grep 'ical feed disabled' /home/uwsgi/backend/logs/azura.log | tail -n 3
```

Two further feed traps, both frozen contract (`docs/api/scheduling.md` §4):

* The **entire query string** is the secret — no `password=` prefix is stripped. A client
  sending `?password=abc` is compared against the stored secret *including* the word
  `password=`, and will be refused.
* `item_guid` is `f"{item.id}{settings.DOMAIN}"`, so **changing `AZURA_DOMAIN` silently
  changes every GUID**. Calendar clients will treat the events as new and may duplicate them.

---

### 4.7 `create-schedule` returns 200 and nothing is scheduled

Symptom: the request answers `200` with an empty body, no `ToolItem`/`WaitItem` rows appear,
and the uwsgi/console log carries a child-process traceback ending in

```
  File ".../multiprocessing/spawn.py", line 132, in _main
    self = reduction.pickle.load(from_parent)
  File ".../scheduling/utils.py", line 26, in <module>
    from resources.models import Tool, ToolQualification, ProcessCategory
django.core.exceptions.AppRegistryNotReady: Apps aren't loaded yet.
```

(The `line 26` is where that import sat when this was measured; the pin added comment lines above
it, so the line number has since moved.)

**Cause: the `multiprocessing` start method, not the scheduler.** Python 3.14 changed the
Linux default from `fork` to `forkserver`. Forkserver *pickles* the process object and
re-imports its module in a cold child, so `scheduling/utils.py` is imported before anything
can call `django.setup()` — the child dies while being unpickled, i.e. before
`WorkerProcess.run()` exists. The view cannot see it: it only calls `start()`, so the route
keeps answering 200.

**Fix in code:** `shared/mp_start.py` pins the interpreter back to `fork` — once per process
in `SharedConfig.ready()`, and again in the `start()` of every process class this project owns
(`WorkerProcess`/`UpdateProcess` in `scheduling`, `BackupRestoreProcess` in `shared/backup.py`).
The container pins it earlier still, at interpreter start-up (`docker/lib/sitecustomize.py`,
`ENV PYTHONPATH=/opt/azura/lib`).

```sh
# The pin logs one line per process. Its absence means the code was not restarted.
grep 'multiprocessing start method' /home/uwsgi/backend/logs/azura.log | tail -n 8
```

Checks, in order:

1. **Is the running code the pinned code?** The pin is in the app, but uwsgi only picks it up
   on restart (§11). `git log -1 -- shared/mp_start.py`, then restart.
2. **Did someone override it?** Nothing in `backend/` may call `set_start_method` except
   `shared/mp_start.py`; the pin uses `force=True`, so it wins even after another import read
   the default.
3. **Is a *third-party* child involved?** It gets whatever the process selected — `fork`,
   after the pin. That is intended: `spawn`/`forkserver` cannot work under uwsgi at all,
   because `sys.executable` there is the uwsgi binary
   (`/opt/azura/venv/bin/uwsgi: invalid option -- 'B'`).
4. **`BackupRestoreProcess` failing the same way?** Same cause, same pin
   (`docs/backup-duplication.md` §2).

The regression guard is `tests/test_multiprocessing_start_method.py`; its counter-test starts
the same child with the pin removed and asserts that it *does* die with `AppRegistryNotReady`,
so the suite cannot quietly stop covering the bug on an interpreter that defaults to `fork`.
The file ends with the positive half — a real `start()`ed child against a real database whose
scheduled rows are read back — because the symptom was only ever visible in those rows.

---

## 5. Data and files

### 5.1 `AZURA_BACKUP_ENCRYPTION_KEY` — never regenerate it

**If you do nothing else with this runbook, remember this section.** Every archive under
`files/backups/` is Fernet-decrypted with a key derived from the **original integer**.
Generating a new value makes every existing backup **permanently unreadable** — there is no
recovery path, because the old key is gone.

* **Do not** rotate it by generating a new random integer.
* **Do** follow the documented multi-version procedure: `docs/backup-rotation.md` §2, using
  `AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS`. That lets old and new keys coexist while archives
  are re-encrypted.
* The value must parse as an **integer**, or startup aborts (§3.3).
* It must not be world-readable (`docs/deployment.md` §3).

If a backup restore fails with a decryption error, **stop and find the original key** before
touching anything else. Re-encrypting or regenerating will destroy the archives.

### 5.2 `files/backups/` must be unreachable over HTTP

Backups are encrypted, but they must not be *fetchable*. `backend/files/` is served through
Django's media routing, and the exposure proof is codified in
`tests/test_media_exposure.py` (11 tests) — run it after any change to `MEDIA_URL`,
`STATIC_URL`, or the URLconf:

```sh
venv/bin/python -m pytest tests/test_media_exposure.py -q
```

A live-server probe was run against a real server with sentinels planted in the media tree;
**no sentinel leaked**. The single 500 seen was `SuspiciousFileOperation` from `safe_join` —
that is the protection **firing correctly**, and its handler is `runserver`-only.
`backend/wsgi.py` has no `StaticFilesHandler`, so under uwsgi that path does not exist.

**The proxy is the untested surface.** The nginx/caddy config that terminates TLS and serves
`/static/` is **not in this repository** (`docs/deployment.md` §12). Django's routing cannot
protect you from a proxy that aliases `/files/` straight to the filesystem. If you change the
proxy, re-run the probe against the *public* hostname, not just `127.0.0.1`.

### 5.3 Permissions

```sh
# The code directory must NOT be writable by the uwsgi user.
ls -ld /home/uwsgi/backend

# The three directories the app must write:
ls -ld /home/uwsgi/backend/{files,staticfiles,logs}

# Secrets must not be world-readable:
ls -l /etc/azura/env
```

If `logs/azura.log` does not exist, `LOGS_DIR` fell back to `None` because the app user could
not create the directory — **logging is silently console-only**. Fix the permissions and
restart; do not assume logging is working.

### 5.4 Migrations are real source

`.gitignore` no longer excludes `migrations/`. They are committed, reviewable source. If a
deploy reports missing migrations, that is a **git problem**, not a database problem — check
that the checkout actually contains them.

### 5.5 Test database safety

`AZURA_TEST_DB_NAME` must **differ** from `AZURA_DB_NAME` and must **not** be one of
`{localhostdb, azura_scratch, azura_prodcopy}`. `tests/conftest.py` raises if you violate
this, because **pytest DROPs its test database on exit**. Pointing it at production is
destructive by design of the guard — but do not test the guard by bypassing it.

### 5.6 No email went out, or activation says "failed" but the account works

The five email templates are opened by a path relative to the **current working directory**
(`shared/utils.py:182`, `shared/serializers.py:82,101,138,170` — `"shared/html/reset.html"`
and friends), not relative to the project. `uwsgi.ini`'s `chdir = /home/uwsgi/backend/` is what
makes that work, so a process launched from anywhere else fails on every template.

```sh
# What each uwsgi process actually thinks its working directory is:
sudo ls -l /proc/$(pgrep -f 'uwsgi.*uwsgi.ini' | head -1)/cwd     # expect .../backend
```

Two shapes of symptom, and they mean the same cause:

| Symptom | Why |
|---|---|
| Password-reset / registration requests answer **500**, traceback in `logs/azura.log` naming a missing `shared/html/*.html` | That site has no handler around the send, so it fails loudly. This is the good case. |
| Account activation answers **"Account activation failed."** but the user *is* active, and no "you are activated" mail arrives | `ActivateView.get` (`shared/views.py:572-607`) swallows everything in a bare `except: pass` **after** `is_active = True` is saved. Nothing is logged. This is `docs/ledger.md` §5.9 — do not re-activate the account, fix the CWD. |

Confirm the user really was activated before doing anything else:

```sql
SELECT email, is_active, email_verified FROM shared_user WHERE email = '<the address>';
```

The interim fix is the launch directory, not the code: start uwsgi with the repository root as
CWD (`chdir` in the ini, or `WorkingDirectory=` in the unit).

---

## 6. Do NOT do these things

Each of these has been considered and rejected. They are listed so an incident does not
produce a plausible-looking but wrong fix.

| Tempting action | Why not |
|---|---|
| Regenerate `AZURA_BACKUP_ENCRYPTION_KEY` | Destroys every existing backup permanently (§5.1). Use the multi-version procedure. |
| Move `/healthz` under `/api/` | `/api/` is the frozen contract. `/healthz` is deliberately at the root so the contract is untouched (`docs/api/*.md`). |
| Add `SECURE_HSTS_PRELOAD` to silence W021 | An operator decision, not an application one (§3.2). |
| Manually `pg_advisory_unlock(741001)` | You do not hold it. Session-level locks self-release when the connection dies (§4.1). |
| "Fix" the 500s on `create-schedule` into 400s | The status codes and message strings are **pinned contract**; the frontend distinguishes cases by the message. `docs/api/scheduling.md` §3.1. |
| Change a verb on `edit/delete/add-schedule-item` or `get-event-log-data` | Frozen contract. Three are POST where REST would say PUT/DELETE; one read is a PUT. `docs/api/scheduling.md` §2.1. |
| Treat a 401 as "just re-login" | A 401 **deletes every cookie except `AUTO_LOGIN_COOKIE`** — it is effectively a forced logout. Repeated 401s mean a session/expiry problem, not user error. |
| Restart uwsgi on a `/healthz` 503 | The database is down, not uwsgi. Restarting drops in-flight requests and changes nothing (§2.1). |
| Trust a 200 from `stop-signal-scheduling` | It only reaches children of *this* worker. Verify via the event-log row (§4.3). |
| Set `AZURA_TEST_DB_NAME` to a production-looking name | `tests/conftest.py` raises for a reason — pytest DROPs it (§5.5). |
| Edit `settings_local.py` on the server | It is a dev artifact and must be **absent**; its insecure key overrides `AZURA_SECRET_KEY` because every flavour imports it last (§3.2). |

---

## 7. Quick reference

```sh
# --- health ---
curl -sS http://127.0.0.1:8000/healthz                       # 200 ok / 503 unavailable
venv/bin/python manage.py check --deploy                      # needs AZURA_SETTINGS_FLAVOUR=prod

# --- logs ---
tail -f /home/uwsgi/backend/logs/azura.log                    # Django: rotating, 5 MiB x 5
journalctl -u azura -f                                         # uwsgi: workers, mules, crashes

# --- the scheduler ---
ps -o pid,ppid,etime,cmd -C python | grep -v grep              # find run children / orphans
# SQL: SELECT * FROM pg_locks WHERE locktype='advisory' AND objid=741001;

# --- what usually goes wrong ---
grep -E 'health event=|ical feed disabled|check_updates failed|week_days=' \
  /home/uwsgi/backend/logs/azura.log | tail -n 20

# --- tests worth running before you touch anything ---
venv/bin/python -m pytest tests/test_healthz.py tests/test_media_exposure.py -q
venv/bin/python -m pytest tests/test_scheduling_contract.py tests/test_scheduling_jobs.py -q
```

**Log format:** `%(asctime)s %(levelname)s %(name)s %(process)d %(message)s`. The
`%(process)d` field is how you tell a worker, a mule and a forked run child apart in a
shared log. No credentials are ever formatted into a log record.

**Loggers:** `azura.health` (the probe), `azura.scheduling` (the scheduler),
`django.request` at `ERROR`.

---

## 8. Escalate when…

* `/healthz` is 503 and PostgreSQL is confirmed up — the connection path or credentials are
  wrong; this is not a restart-shaped problem.
* A backup cannot be decrypted and you cannot locate the original key (§5.1). **Stop.**
* The scheduler lock is held with no run visible for an extended period. Note that
  `harakiri = 1800` (30 minutes, inherited) **never reaches the scheduler child** — it is not
  a request — so a wedged child will not time itself out. It has to be found and killed
  (§4.1). Lowering harakiri is an operator decision, because `get-schedule-data` on a large
  schedule may legitimately be slow (`docs/deployment.md` §5).
* You are about to change the proxy config. It is **not in this repository** and is the
  single biggest untested surface in the deployment (`docs/deployment.md` §12).
* Any fix would change a status code or a message string on an `/api/` route. That is a
  contract change and needs sign-off, not an on-call improvisation.

Everything in `docs/deployment.md` §12 (known gaps) and `docs/ledger.md` is **accepted and
tracked** — reading those first will save you from re-litigating a decision that was already
made deliberately.